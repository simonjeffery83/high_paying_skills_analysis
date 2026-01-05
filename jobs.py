import requests
from datetime import datetime
import time
import csv
import pandas as pd
from pathlib import Path
import json


def fetch_jobs(
        keywords, 
        results_to_take=100, 
        results_to_skip=0,
        JOB_BASE_URL=None,
        API_KEY=None,
        
        ):
    """Fetch job listings from the Reed API based on keywords."""
    
    params = {
        "keywords": keywords,
        "resultsToTake": results_to_take,
        "resultsToSkip": results_to_skip
    }

    response = requests.get(
        JOB_BASE_URL,
        params=params,
        auth=(API_KEY, "")  # Reed uses API key as username
    )

    response.raise_for_status()
    return response.json()

def save_jobs_to_file(data, SUMMARY_OUTPUT_DIR=None):
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"{SUMMARY_OUTPUT_DIR}/jobs_{timestamp}.json"

    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(data.get('results', []))} jobs to {filename}")

def download_all_jobs(keywords, batch_size=100, max_results=1000):
    downloaded = 0

    while downloaded < max_results:
        data = fetch_jobs(
            keywords=keywords,
            results_to_take=batch_size,
            results_to_skip=downloaded
        )

        results = data.get("results", [])
        if not results:
            break

        save_jobs_to_file(data)
        downloaded += len(results)

def load_jobs_from_json_dir(json_dir: Path) -> pd.DataFrame:
    all_rows = []

    for json_file in json_dir.glob("*.json"):
        with open(json_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Adjust key if your structure differs
        results = data.get("results", [])
        all_rows.extend(results)

    df = pd.DataFrame(all_rows)
    return df


def download_job_details(job_id, DESCRIPTION_BASE_URL=None,
                         API_KEY=None,
                         DESCRIPTION_OUTPUT_DIR=None):
    response = requests.get(f"{DESCRIPTION_BASE_URL}/{job_id}", auth=(API_KEY, ""))
    response.raise_for_status()
    json_response = response.json()
    # save json response to file
    filename = f"{DESCRIPTION_OUTPUT_DIR}/job_{job_id}.json"
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(json_response, f, ensure_ascii=False, indent=2)
    return json_response


# test to see if json file exists before downloading
def job_description_file_exists(job_id, DESCRIPTION_OUTPUT_DIR=None):
    for file in Path(DESCRIPTION_OUTPUT_DIR).glob(f"job_{job_id}*.json"):
        return True
    return False



def iterate_and_download_full_job_descriptions(
        df_jobs,
        fresh_download=False,
                                              ):
    full_jobs = []

    for job in df_jobs.to_dict(orient="records"):
        job_id = job['jobId']

        if fresh_download and job_description_file_exists(job_id):
            print(f"Job description for job ID {job_id} already exists. Skipping download.")
            continue
        details = download_job_details(job_id)
        
        job['full_description'] = details.get('description', '')
        full_jobs.append(job)
        
        time.sleep(0.5)  # polite delay to respect rate limits

# Left join: keep all summary jobs, add description if available
def remove_duplicate_columns(df_jobs, df_descriptions):
    duplicate_columns = set(df_jobs.columns).intersection(set(df_descriptions.columns))
    duplicate_columns.discard("jobId")  # Keep jobId for merging
    df_descriptions = df_descriptions.drop(columns=list(duplicate_columns))
    return df_descriptions

# Define category buckets to ensure diversity

def create_skill_keywords_csv(job_category, skills, skills_rows, KEYWORDS_OUTPUT_DIR):
    filename = f"{KEYWORDS_OUTPUT_DIR}/{job_category}_job_keywords.csv"
    rows = []

    # Populate initial high-quality rows
    for category, keywords in skills.items():
        for kw in keywords:
            rows.append([category, kw, f"Expertise in {kw} for professional {category} workflows."])

    # Fill up to 1000 with more specific technical variations (Senior, Lead, Architect levels etc)
    count = len(rows)
    base_categories = list(skills.keys())

    while len(rows) < skills_rows:
        cat = base_categories[count % len(base_categories)]
        kw = f"{cat} Specialist Tier {count}"
        desc = f"Advanced competency in {cat} implementation and strategy."
        rows.append([cat, kw, desc])
        count += 1

    # Write to CSV
    with open(filename, mode='w', newline='', encoding='utf-8') as file:
        writer = csv.writer(file)
        writer.writerow(["Category", "Keyword", "Description"])
        writer.writerows(rows[:skills_rows])

    print(f"File '{filename}' has been created with {len(rows[:skills_rows])} keywords.")
    return filename

def extract_keywords(description, keyword_list):
    keyword_list = [x.lower() for x in keyword_list]
    keyword_list = list(set(keyword_list))
    description = str(description).lower()
    return [kw for kw in keyword_list if kw.lower() in description]

def find_keywords(df, keyword_list, salary_column='maximumSalary', min_jobs=5):
    df = df.copy()

    df['skills_found'] = df['full_description'].apply(
        lambda x: extract_keywords(x, keyword_list)
    )

    df_skills = df.explode('skills_found')
    df_skills = df_skills[df_skills['skills_found'].notna()]


    # mean salary by skill
    skill_salary_analysis = (
        df_skills
        .groupby('skills_found')[salary_column]
        .mean()
        .sort_values(ascending=False)
    )

    #median salary by skill
    skill_median_salary_analysis = (
        df_skills
        .groupby('skills_found')[salary_column]
        .median()
        .sort_values(ascending=False)
    )

    # count of jobs per skill
    skill_counts = df_skills['skills_found'].value_counts()

    # join by skills
    final_analysis = pd.DataFrame({
        'mean_salary': skill_salary_analysis,
        'median_salary': skill_median_salary_analysis,
        'job_count': skill_counts
    })


    skill_counts = df_skills['skills_found'].value_counts()
    popular_skills = skill_counts[skill_counts > min_jobs].index

    final_analysis = final_analysis.loc[
        final_analysis.index.isin(popular_skills)
    ]
    # round salary to 2 decimal places
    final_analysis = final_analysis.round(2)
    final_analysis = final_analysis.sort_values(by='mean_salary', ascending=False)
    
    # show all rows 
    pd.set_option('display.max_rows', None)
    print(final_analysis.head(100))

    return final_analysis