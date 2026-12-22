import os
from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, Form, Header, HTTPException
from fastapi.responses import Response

from pdf_agent import AgentState, run_agent, get_agent_llm
from review_pipeline import review_contract
from study_pipeline import study_annotate
from signing import router as signing_router

load_dotenv()
app = FastAPI(title="PDFCraft AI API")

def check_key(key):
    if not key or key != os.getenv("PDFCRAFT_API_KEY"):
        raise HTTPException(status_code=401, detail="Bad API key")

app.include_router(signing_router)
@app.get("/")
def home():
    return {"app": "PDFCraft AI API", "docs": "/docs", "endpoints": ["/agent", "/review", "/study"]}
@app.post("/agent")
def agent(file: UploadFile, goal: str = Form(...), x_api_key: str = Header(None)):
    check_key(x_api_key)
    state = AgentState(file.file.read(), allow_delete=False)   # delete stays off
    result = run_agent(get_agent_llm(), state, goal)
    return Response(state.pdf, media_type="application/pdf",
                    headers={"X-Answer": result["answer"][:200].replace("\n", " "),
                             "X-Finished": str(result["finished"])})

@app.post("/review")
def review(file: UploadFile, focus: str = Form(""), x_api_key: str = Header(None)):
    check_key(x_api_key)
    r = review_contract(file.file.read(), file.filename, focus)
    if "error" in r:
        raise HTTPException(status_code=422, detail=r["error"])
    return Response(r["pdf"], media_type="application/pdf",
                    headers={"X-Stats": str(r["stats"]).replace("\n", " ")})

@app.post("/study")
def study(file: UploadFile, request: str = Form(...), x_api_key: str = Header(None)):
    check_key(x_api_key)
    r = study_annotate(file.file.read(), file.filename, request)
    if "error" in r:
        raise HTTPException(status_code=422, detail=r["error"])
    return Response(r["pdf"], media_type="application/pdf")