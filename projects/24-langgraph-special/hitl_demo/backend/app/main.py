import sys
import os

# Add the parent directory to the path so we can import app module
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fastapi import FastAPI
from app.api import router
from app.cors_config import add_cors_middleware

app = FastAPI()
add_cors_middleware(app)
app.include_router(router)

if __name__ == '__main__':
    # setup_logger()
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)