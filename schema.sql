CREATE TABLE IF NOT EXISTS quizzes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_source TEXT NOT NULL,       -- 原始文本或 OCR 结果
    quiz_data TEXT NOT NULL,        -- JSON 格式的题目列表 [{type: 'mcq', question: '...', options: [], answer: '...'}]
    study_date DATE DEFAULT (DATE('now')), -- 你强调的手动可调复习日期
    category TEXT DEFAULT 'General',-- 分类（如：计算机、英语、读书笔记）
    tags TEXT,                      -- 标签（如：git, dchp）
    source_url TEXT,                -- 来源链接（如 Wikipedia）
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
