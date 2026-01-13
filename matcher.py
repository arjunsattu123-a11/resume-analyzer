def match_skills(resume_skills, job_skills):
    matched = set(resume_skills) & set(job_skills)

    if not job_skills:
        return 0

    score = (len(matched) / len(job_skills)) * 100
    return round(score, 2)
