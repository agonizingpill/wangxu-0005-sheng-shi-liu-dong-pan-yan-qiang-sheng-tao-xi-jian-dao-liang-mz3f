import os

os.environ.setdefault("DATABASE_URL", "postgresql://wangxu:wangxu-local-only@127.0.0.1:17924/wangxu")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("PROJECT_ID", "wangxu-0005")
os.environ.setdefault("JWT_SECRET", "test-secret-with-at-least-32-characters")
