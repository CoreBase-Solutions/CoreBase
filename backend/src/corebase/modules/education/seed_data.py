"""Curated Education seed data: standard Study Abroad checklist & sample EU universities."""

from __future__ import annotations

from typing import Any

STANDARD_ABROAD_DOCS: tuple[tuple[str, str], ...] = (
    ("passport", "International Passport"),
    ("transcript", "Academic Transcript"),
    ("diploma", "High School / University Diploma"),
    ("language", "Language Certificate (IELTS / TOEFL)"),
    ("cv", "Curriculum Vitae (CV)"),
    ("motivation", "Motivation Letter (SOP)"),
    ("recommendation", "Recommendation Letters"),
    ("financial", "Bank / Financial Statement"),
)

SAMPLE_UNIVERSITIES: list[dict[str, Any]] = [
    {
        "name": "University of Twente",
        "country": "Netherlands",
        "city": "Enschede",
        "website": "https://www.utwente.nl",
        "ranking_system": "QS World University Rankings",
        "ranking_year": 2027,
        "ranking_position": 244,
        "commission_rate_percent": "10",
        "programs": [
            {
                "name": "BSc Technical Computer Science",
                "degree_level": "bachelor",
                "study_language": "English",
                "academic_year": "2026/2027",
                "tuition_min": "13500",
                "tuition_max": "14500",
                "currency": "EUR",
                "living_month_min": "950",
                "living_month_max": "1250",
                "admission_criteria": (
                    "VWO-equivalent secondary diploma with strong Mathematics; IELTS 6.0 "
                    "(min 5.5 per section) or TOEFL iBT 80."
                ),
                "source_url": "https://www.utwente.nl/en/education/bachelor/programmes/technical-computer-science/",
                "requirements_json": [
                    {
                        "exam_type": "ielts",
                        "minimum_score": "6.0",
                        "minimum_section_score": "5.5",
                        "alternative_group": "english",
                    },
                    {
                        "exam_type": "toefl",
                        "minimum_score": "80",
                        "minimum_section_score": "18",
                        "alternative_group": "english",
                    },
                ],
            },
        ],
    },
    {
        "name": "Universidad Autonoma de Madrid (UAM)",
        "country": "Spain",
        "city": "Madrid",
        "website": "https://www.uam.es",
        "ranking_system": "QS World University Rankings",
        "ranking_year": 2027,
        "ranking_position": 215,
        "commission_rate_percent": "8",
        "programs": [
            {
                "name": "Bachelor in International Business & Economics",
                "degree_level": "bachelor",
                "study_language": "English / Spanish",
                "academic_year": "2026/2027",
                "tuition_min": "1800",
                "tuition_max": "6800",
                "currency": "EUR",
                "living_month_min": "900",
                "living_month_max": "1300",
                "admission_criteria": (
                    "Homologated high-school diploma + UNEDasiss / GPA >= 75/100; IELTS 6.0."
                ),
                "source_url": "https://www.uam.es/uam/en/inicio",
                "requirements_json": [
                    {
                        "exam_type": "gpa_100",
                        "minimum_score": "75",
                        "minimum_section_score": None,
                        "alternative_group": None,
                    },
                    {
                        "exam_type": "ielts",
                        "minimum_score": "6.0",
                        "minimum_section_score": "5.5",
                        "alternative_group": None,
                    },
                ],
            },
        ],
    },
    {
        "name": "University of Lisbon (Instituto Superior Tecnico)",
        "country": "Portugal",
        "city": "Lisbon",
        "website": "https://tecnico.ulisboa.pt",
        "ranking_system": "QS World University Rankings",
        "ranking_year": 2027,
        "ranking_position": 260,
        "commission_rate_percent": "10",
        "programs": [
            {
                "name": "BSc Computer Science & Engineering",
                "degree_level": "bachelor",
                "study_language": "English / Portuguese",
                "academic_year": "2026/2027",
                "tuition_min": "7000",
                "tuition_max": "7000",
                "currency": "EUR",
                "living_month_min": "850",
                "living_month_max": "1150",
                "admission_criteria": (
                    "International student statute: strong Mathematics "
                    "(SAT >= 1200 with Math >= 600) and IELTS >= 6.0."
                ),
                "source_url": "https://tecnico.ulisboa.pt/en/",
                "requirements_json": [
                    {
                        "exam_type": "sat",
                        "minimum_score": "1200",
                        "minimum_section_score": "600",
                        "alternative_group": None,
                    },
                    {
                        "exam_type": "ielts",
                        "minimum_score": "6.0",
                        "minimum_section_score": "5.5",
                        "alternative_group": None,
                    },
                ],
            },
        ],
    },
    {
        "name": "Politecnico di Torino",
        "country": "Italy",
        "city": "Turin",
        "website": "https://www.polito.it",
        "ranking_system": "QS World University Rankings",
        "ranking_year": 2027,
        "ranking_position": 241,
        "commission_rate_percent": "12",
        "programs": [
            {
                "name": "BSc Computer Engineering (English Track)",
                "degree_level": "bachelor",
                "study_language": "English",
                "academic_year": "2026/2027",
                "tuition_min": "156",
                "tuition_max": "3900",
                "currency": "EUR",
                "living_month_min": "750",
                "living_month_max": "1050",
                "admission_criteria": (
                    "12 years schooling + PoliTO TIL-I >= 52 OR SAT >= 1040 (min 520 Reading & "
                    "520 Math); IELTS >= 5.5."
                ),
                "source_url": "https://www.polito.it/en/education/bachelor-s-degree-programmes",
                "requirements_json": [
                    {
                        "exam_type": "sat",
                        "minimum_score": "1040",
                        "minimum_section_score": "520",
                        "alternative_group": "polito_entry",
                    },
                    {
                        "exam_type": "til_i",
                        "minimum_score": "52",
                        "minimum_section_score": None,
                        "alternative_group": "polito_entry",
                    },
                    {
                        "exam_type": "ielts",
                        "minimum_score": "5.5",
                        "minimum_section_score": "5.0",
                        "alternative_group": None,
                    },
                ],
            },
        ],
    },
]
