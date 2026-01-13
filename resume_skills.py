def extract_skills(text):
    with open("skills.txt", "r") as file:
        skills = [skill.strip().lower() for skill in file]

    found_skills = []

    text = text.lower()

    for skill in skills:
        if skill in text:
            found_skills.append(skill)

    return found_skills
