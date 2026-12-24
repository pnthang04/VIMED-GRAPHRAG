"""Clean the crawled government pages and keep those about diseases common in Vietnam.

python scripts/select_gov.py --pages pages.jsonl --out articles_deep.jsonl

Each kept page gets the name of its disease: many pages are headed only "Treatment" or "Symptoms".
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from graph.openie import split_passage  # noqa: E402

# disease: address prefixes, without "www."
DISEASES = {
    "Dengue": "cdc.gov/dengue", "Tuberculosis": "cdc.gov/tb",
    "Hepatitis A": "cdc.gov/hepatitis-a niddk.nih.gov/health-information/liver-disease/viral-hepatitis/hepatitis-a",
    "Hepatitis B": "cdc.gov/hepatitis-b niddk.nih.gov/health-information/liver-disease/viral-hepatitis/hepatitis-b",
    "Hepatitis C": "cdc.gov/hepatitis-c niddk.nih.gov/health-information/liver-disease/viral-hepatitis/hepatitis-c",
    "Diabetes": "cdc.gov/diabetes niddk.nih.gov/health-information/diabetes",
    "High blood pressure": "cdc.gov/high-blood-pressure nhlbi.nih.gov/health/high-blood-pressure",
    "Stroke": "cdc.gov/stroke nhlbi.nih.gov/health/stroke",
    "Coronary heart disease": "nhlbi.nih.gov/health/coronary-heart-disease", "Heart disease": "cdc.gov/heart-disease",
    "Heart attack": "nhlbi.nih.gov/health/heart-attack", "Heart failure": "nhlbi.nih.gov/health/heart-failure",
    "Atrial fibrillation": "nhlbi.nih.gov/health/atrial-fibrillation", "Angina": "nhlbi.nih.gov/health/angina",
    "High blood cholesterol": "cdc.gov/cholesterol nhlbi.nih.gov/health/blood-cholesterol",
    "Asthma": "cdc.gov/asthma nhlbi.nih.gov/health/asthma",
    "COPD": "cdc.gov/copd nhlbi.nih.gov/health/copd womenshealth.gov/a-z-topics/chronic-obstructive-pulmonary-disease",
    "Pneumonia": "cdc.gov/pneumonia nhlbi.nih.gov/health/pneumonia", "Pneumococcal disease": "cdc.gov/pneumococcal",
    "Kidney disease": "cdc.gov/kidney-disease niddk.nih.gov/health-information/kidney-disease/chronic-kidney-disease-ckd",
    "Kidney failure": "niddk.nih.gov/health-information/kidney-disease/kidney-failure",
    "Kidney stones": "niddk.nih.gov/health-information/urologic-diseases/kidney-stones",
    "Cirrhosis": "niddk.nih.gov/health-information/liver-disease/cirrhosis",
    "Fatty liver disease": "niddk.nih.gov/health-information/liver-disease/nafld-nash",
    "Gastritis": "niddk.nih.gov/health-information/digestive-diseases/gastritis-gastropathy",
    "Peptic ulcer": "niddk.nih.gov/health-information/digestive-diseases/peptic-ulcers-stomach-ulcers",
    "Acid reflux": "niddk.nih.gov/health-information/digestive-diseases/acid-reflux-ger-gerd-adults",
    "Gallstones": "niddk.nih.gov/health-information/digestive-diseases/gallstones",
    "Pancreatitis": "niddk.nih.gov/health-information/digestive-diseases/pancreatitis",
    "Irritable bowel syndrome": "niddk.nih.gov/health-information/digestive-diseases/irritable-bowel-syndrome",
    "Diarrhea": "niddk.nih.gov/health-information/digestive-diseases/diarrhea",
    "Food poisoning": "niddk.nih.gov/health-information/digestive-diseases/food-poisoning",
    "Appendicitis": "niddk.nih.gov/health-information/digestive-diseases/appendicitis",
    "Hyperthyroidism": "niddk.nih.gov/health-information/endocrine-diseases/hyperthyroidism",
    "Hypothyroidism": "niddk.nih.gov/health-information/endocrine-diseases/hypothyroidism",
    "Flu": "cdc.gov/flu", "COVID-19": "cdc.gov/covid", "RSV": "cdc.gov/rsv", "Measles": "cdc.gov/measles",
    "Mumps": "cdc.gov/mumps", "Rubella": "cdc.gov/rubella", "Chickenpox": "cdc.gov/chickenpox", "Shingles": "cdc.gov/shingles",
    "Whooping cough": "cdc.gov/pertussis cdc.gov/whooping-cough", "Tetanus": "cdc.gov/tetanus", "Diphtheria": "cdc.gov/diphtheria",
    "Polio": "cdc.gov/polio", "Rabies": "cdc.gov/rabies", "Hand, foot, and mouth disease": "cdc.gov/hand-foot-mouth",
    "Malaria": "cdc.gov/malaria", "Japanese encephalitis": "cdc.gov/japanese-encephalitis", "Meningitis": "cdc.gov/meningitis",
    "Typhoid fever": "cdc.gov/typhoid-fever", "Cholera": "cdc.gov/cholera", "Rotavirus": "cdc.gov/rotavirus",
    "Norovirus": "cdc.gov/norovirus", "Salmonella infection": "cdc.gov/salmonella", "Leptospirosis": "cdc.gov/leptospirosis",
    "Melioidosis": "cdc.gov/melioidosis", "Zika": "cdc.gov/zika", "HIV": "cdc.gov/hiv", "HPV infection": "cdc.gov/hpv",
    "Syphilis": "cdc.gov/syphilis womenshealth.gov/a-z-topics/syphilis",
    "Gonorrhea": "cdc.gov/gonorrhea womenshealth.gov/a-z-topics/gonorrhea",
    "Chlamydia": "cdc.gov/chlamydia womenshealth.gov/a-z-topics/chlamydia",
    "Scabies": "cdc.gov/scabies", "Pinworm infection": "cdc.gov/pinworm", "Thalassemia": "cdc.gov/thalassemia nhlbi.nih.gov/health/thalassemia",
    "Anemia": "nhlbi.nih.gov/health/anemia", "Iron-deficiency anemia": "womenshealth.gov/a-z-topics/iron-deficiency-anemia",
    "Obesity": "cdc.gov/obesity nhlbi.nih.gov/health/overweight-and-obesity", "Epilepsy": "cdc.gov/epilepsy",
    "Osteoporosis": "womenshealth.gov/a-z-topics/osteoporosis", "Migraine": "womenshealth.gov/a-z-topics/migraine",
    "Urinary tract infection": "cdc.gov/uti womenshealth.gov/a-z-topics/urinary-tract-infections",
    "Uterine fibroids": "womenshealth.gov/a-z-topics/uterine-fibroids", "Endometriosis": "womenshealth.gov/a-z-topics/endometriosis",
    "Polycystic ovary syndrome": "womenshealth.gov/a-z-topics/polycystic-ovary-syndrome",
    "Depression": "nimh.nih.gov/health/topics/depression womenshealth.gov/mental-health/mental-health-conditions/depression",
    "Insomnia": "nhlbi.nih.gov/health/insomnia", "Sleep apnea": "nhlbi.nih.gov/health/sleep-apnea",
    "Venous thromboembolism": "nhlbi.nih.gov/health/venous-thromboembolism",
    "Liver cancer": "cancer.gov/types/liver", "Lung cancer": "cancer.gov/types/lung cdc.gov/lung-cancer",
    "Stomach cancer": "cancer.gov/types/stomach", "Colorectal cancer": "cancer.gov/types/colorectal",
    "Cervical cancer": "cancer.gov/types/cervical cdc.gov/cervical-cancer", "Thyroid cancer": "cancer.gov/types/thyroid",
    "Breast cancer": "cancer.gov/types/breast",
    "Glaucoma": "nei.nih.gov/learn-about-eye-health/eye-conditions-and-diseases/glaucoma nei.nih.gov/eye-health-information/eye-conditions-and-diseases/glaucoma",
    "Cataracts": "nei.nih.gov/learn-about-eye-health/eye-conditions-and-diseases/cataracts nei.nih.gov/eye-health-information/eye-conditions-and-diseases/cataracts",
}
OFF_TOPIC = re.compile(
    r"/(living-with|life-with|stories|survivors?|caregivers?|find(ing)?-|about-us|programs?|communicat|publichealth|schools?|workplace|employers|"
    r"laborator|consortium|trials|research|surveillance|data|php|hcp|childhood|child-|animals?|pets?|state-local|policy|questions?-(to|for)|clinical-trial|coping|support|"
    r"spotlight|stigma|health-equity|[^/]*survivorship|resources|recipes|meal|holiday|travel|shelters|correctional|season|whats-new|glossary)", re.I)
DROP = re.compile(
    r"language switcher|toll-free|clearinghouse|adobe reader|clinical trials (search|supported)|public domain|@[a-z]+\.|https?://|\bdoi\b|"
    r"\(?\d{3}\)?[ -]\d{3}-\d{4}|1-8\d\d-|^(to )?learn more|^for (more )?(information|help)|^visit |^see also|^what cdc is doing|"
    r"nci's website|et al\b|^\d+\.?$|^(key points|at a glance|yes|no)[.:]?$|side effects page|^more information", re.I)
REFERENCES = re.compile(r"(references|sources|citations|bibliography|works cited)[.:]", re.I)


def clean(text):
    sentences = re.split(r"(?<=[.?!:;]) ", text)
    for n, sentence in enumerate(sentences):
        if n > len(sentences) * 0.5 and REFERENCES.fullmatch(sentence):
            sentences = sentences[:n]
            break
    return " ".join(s for s in sentences if not DROP.search(s))


def disease_of(url):
    address = urlparse(url).netloc.removeprefix("www.") + urlparse(url).path
    for disease, prefixes in DISEASES.items():
        if any(re.match(re.escape(prefix) + r"(?![a-z0-9-])", address) for prefix in prefixes.split()):
            return disease
    return None


def select(records):
    kept, texts, ids = [], set(), set()
    for record in records:
        article = record.get("article")
        disease = article and disease_of(article["source_url"])
        if not disease or OFF_TOPIC.search(urlparse(article["source_url"]).path):
            continue
        text = clean(article["summary"])
        if len(text.split()) < 100 or text in texts or article["id"] in ids:
            continue
        texts.add(text)
        ids.add(article["id"])
        kept.append(article | {"disease": disease, "summary": text})
    return kept


def main():
    parser = argparse.ArgumentParser(description="Clean crawled pages and keep those about common diseases")
    parser.add_argument("--pages", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    with open(args.pages, encoding="utf-8") as lines:
        kept = select(map(json.loads, lines))
    with open(args.out, "w", encoding="utf-8", newline="\n") as out:
        out.writelines(json.dumps(article, ensure_ascii=False) + "\n" for article in kept)
    parts = sum(len(split_passage(article["summary"])) for article in kept)
    print(len(kept), "articles,", sum(len(a["summary"].split()) for a in kept), "words,", parts, "graph parts")
    counts = Counter(article["disease"] for article in kept)
    print("diseases:", dict(counts.most_common()))
    print("without a page:", [d for d in DISEASES if d not in counts])


if __name__ == "__main__":
    main()
