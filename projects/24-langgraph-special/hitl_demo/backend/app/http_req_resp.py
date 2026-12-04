from pydantic import BaseModel
from typing import Optional
from typing import Literal
from typing import Literal

# 用户初始请求
class StartRequest(BaseModel):
    human_request: str

# # 用户后续请求
class ResumeRequest(BaseModel):
    thread_id: str
    review_action: Literal["approved", "feedback"]
    human_comment: Optional[str] = None

# 给前端界面的答复
class GraphResponse(BaseModel):
    thread_id: str
    run_status: Literal["finished", "user_feedback"]
    assistant_response: Optional[str] = None
