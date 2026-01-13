from fastapi import FastAPI, UploadFile, File, Form
from resume_reader import read_resume
from resume_skills import extract_skills
from matcher import match_skills

app = FastAPI()

@app.get("/")
def home():
    return {"message": "Resume Analyzer API running"}

@app.post("/analyze")
def analyze_resume():
    resume_path = r"C:\Users\Arujun\Downloads\Arjun_Resume.pdf"

    resume_text = read_resume(resume_path)
    resume_skills = extract_skills(resume_text)

    job_skills = ["python", "fastapi", "sql"]
    score = match_skills(resume_skills, job_skills)

    return {
        "skills_found": resume_skills,
        "match_score": score
    }
