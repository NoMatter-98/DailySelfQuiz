import os
import json
import sqlite3
import asyncio
from datetime import date
from typing import List, Optional, Dict
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
import openai  # OpenAI & DeepSeek (OpenAI-compatible)
import google.generativeai as genai # Gemini

# 加载 .env
load_dotenv()

app = FastAPI(title="SelfQuiz - Backend (Multi-Engine)")

# 允许跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_PATH = "selfquiz.db"
PROMPTS_DIR = "prompts"

# --- 模型配置 ---
MODELS = {
    "openai": {"model": "gpt-4o-mini", "api_key": os.getenv("OPENAI_API_KEY")},
    "deepseek": {
        "model": "deepseek-chat", 
        "api_key": os.getenv("DEEPSEEK_API_KEY"),
        "base_url": "https://api.deepseek.com"
    },
    "gemini": {"model": "gemini-3-flash-preview", "api_key": os.getenv("GEMINI_API_KEY")}
}

# --- 数据模型 ---
class QuizItem(BaseModel):
    type: str
    question: str
    options: Optional[List[str]] = None
    answer: str
    explanation: Optional[str] = None
    tree_data: Optional[Dict] = None

class SaveQuizRequest(BaseModel):
    raw_source: str
    quiz_data: List[QuizItem]
    study_date: Optional[date] = date.today()
    category: Optional[str] = "General"
    tags: Optional[str] = ""

# --- 数据库初始化 ---
def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        with open("schema.sql", "r", encoding="utf-8") as f:
            conn.executescript(f.read())

@app.on_event("startup")
def startup():
    if not os.path.exists(DB_PATH):
        init_db()

# --- 辅助函数：调用 AI ---
async def call_ai(provider: str, system_prompt: str, user_text: str):
    config = MODELS.get(provider)
    if not config or not config["api_key"]:
        raise HTTPException(status_code=400, detail=f"Provider {provider} not configured or missing API Key")

    try:
        if provider in ["openai", "deepseek"]:
            # 使用 OpenAI SDK (DeepSeek 是 OpenAI 兼容的)
            openai.api_key = config["api_key"]
            if "base_url" in config:
                openai.api_base = config["base_url"]
            else:
                openai.api_base = "https://api.openai.com/v1"

            response = await asyncio.to_thread(
                openai.ChatCompletion.create,
                model=config["model"],
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"输入内容：\n{user_text}"}
                ],
                temperature=0.7
            )
            return response.choices[0].message.content.strip()

        elif provider == "gemini":
            genai.configure(api_key=config["api_key"])
            model = genai.GenerativeModel(config["model"])
            # Gemini 通常不分 system/user，我们将它们合并
            combined_prompt = f"{system_prompt}\n\n以下是需要处理的内容：\n{user_text}"
            response = await asyncio.to_thread(model.generate_content, combined_prompt)
            return response.text.strip()

    except Exception as e:
        raise Exception(f"AI Provider Error ({provider}): {str(e)}")

# --- 核心接口 ---

@app.get("/templates")
def get_templates():
    if not os.path.exists(PROMPTS_DIR): return []
    return [f.replace(".txt", "") for f in os.listdir(PROMPTS_DIR) if f.endswith(".txt")]

@app.get("/providers")
def get_providers():
    """返回当前已配置 API Key 的可用引擎"""
    return [p for p, cfg in MODELS.items() if cfg["api_key"]]

@app.post("/generate")
async def generate_quiz(
    text: str = Form(...), 
    template_name: str = Form(...),
    provider: str = Form("openai") # 默认选 OpenAI
):
    template_path = os.path.join(PROMPTS_DIR, f"{template_name}.txt")
    if not os.path.exists(template_path):
        raise HTTPException(status_code=404, detail="Template not found")
    
    with open(template_path, "r", encoding="utf-8") as f:
        prompt_template = f.read()

    try:
        content = await call_ai(provider, prompt_template, text)
        
        # 统一清理 Markdown 代码块
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()
        
        quiz_json = json.loads(content)
        return {"quiz_data": quiz_json, "provider": provider}
    except Exception as e:
        print(f"Error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/quizzes")
async def save_quiz(req: SaveQuizRequest):
    try:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO quizzes (raw_source, quiz_data, study_date, category, tags) VALUES (?, ?, ?, ?, ?)",
                (req.raw_source, json.dumps([item.dict() for item in req.quiz_data], ensure_ascii=False), 
                 str(req.study_date), req.category, req.tags)
            )
            conn.commit()
            return {"id": cursor.lastrowid, "message": "Saved successfully!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/quizzes")
async def list_quizzes(category: Optional[str] = None):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        query = "SELECT * FROM quizzes"
        params = []
        if category:
            query += " WHERE category = ?"
            params.append(category)
        query += " ORDER BY study_date DESC"
        
        rows = cursor.execute(query, params).fetchall()
        results = []
        for row in rows:
            d = dict(row)
            d['quiz_data'] = json.loads(d['quiz_data'])
            results.append(d)
        return results

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
