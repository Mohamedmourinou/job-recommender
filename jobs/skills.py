"""Skills named in offers and CVs, with their spellings. Used to explain a match: what the offer asks
for, what the CV shows, what is missing. Matching itself is semantic (embeddings), see match.py."""

from __future__ import annotations

import re
from functools import cache

from jobs.internship import fold

# canonical name -> patterns, on lower-case text without accents
SKILLS: dict[str, list[str]] = {
    # languages
    "Python": [r"python"],
    "SQL": [r"sql", r"t-sql", r"pl/sql"],
    "R": [r"(?<![\w-])r(?![\w-])(?= ?(,|et|/|ou|\)|studio|shiny))", r"rstudio"],
    "Java": [r"java(?!script)"],
    "Scala": [r"scala"],
    "C++": [r"c\+\+"],
    "JavaScript / TypeScript": [r"javascript", r"typescript", r"node\.?js"],
    "Bash / Linux": [r"bash", r"shell", r"linux", r"unix"],
    "VBA": [r"vba"],
    "SAS": [
        r"logiciel sas",
        r"sas (base|guide|viya|enterprise)",
        r"(?<=python, )sas",
        r"(?<=r, )sas",
        r"sas(?=, (python|r|sql))",
    ],
    # data handling
    "Pandas": [r"pandas"],
    "NumPy": [r"numpy"],
    "Spark": [r"spark", r"pyspark", r"databricks"],
    "Kafka": [r"kafka"],
    "Airflow": [r"airflow"],
    "dbt": [r"dbt"],
    "ETL / pipelines": [r"etl", r"elt", r"pipelines? de donnees", r"data pipelines?"],
    "Bases NoSQL": [r"nosql", r"mongodb", r"cassandra", r"redis", r"elasticsearch"],
    "PostgreSQL": [r"postgres(ql)?"],
    "Data warehouse": [r"data ?warehouse", r"entrepot de donnees", r"snowflake", r"bigquery", r"redshift"],
    # machine learning / AI
    "Machine learning": [r"machine learning", r"apprentissage automatique", r"\bml\b"],
    "Deep learning": [r"deep learning", r"apprentissage profond", r"reseaux? de neurones", r"neural networks?"],
    "Scikit-learn": [r"scikit-?learn", r"sklearn"],
    "PyTorch": [r"pytorch", r"torch"],
    "TensorFlow / Keras": [r"tensorflow", r"keras"],
    "XGBoost / LightGBM": [r"xgboost", r"lightgbm", r"catboost", r"gradient boosting"],
    "NLP": [r"nlp", r"traitement (automatique )?du langage", r"natural language processing"],
    "LLM / IA générative": [
        r"llms?",
        r"ia generative",
        r"generative ai",
        r"genai",
        r"gpt",
        r"large language models?",
        r"modeles? de langage",
    ],
    "RAG": [r"rag", r"retrieval[- ]augmented"],
    "Agents IA": [r"agents? (ia|intelligents?|autonomes?|conversationnels?)", r"ai agents?", r"agentic", r"langgraph"],
    "LangChain / LlamaIndex": [r"langchain", r"llama ?index"],
    "Hugging Face / Transformers": [r"hugging ?face", r"transformers", r"bert"],
    "Prompt engineering": [r"prompt engineering", r"prompting"],
    "Bases vectorielles": [
        r"bases? (de donnees )?vectorielles?",
        r"vector (database|store)s?",
        r"faiss",
        r"qdrant",
        r"pinecone",
        r"chroma",
        r"pgvector",
        r"weaviate",
        r"milvus",
    ],
    "Computer vision": [r"computer vision", r"vision par ordinateur", r"opencv", r"traitement d'images?", r"yolo"],
    "Séries temporelles": [r"series? temporelles?", r"time series", r"forecasting", r"prevision"],
    "Statistiques": [r"statistiques?", r"statistics", r"econometrie", r"probabilites"],
    "MLOps": [r"mlops", r"mlflow", r"industrialisation (des |de )?modeles?", r"kubeflow"],
    "Évaluation de modèles": [r"evaluation (des |de )?(modeles?|llm)", r"a/b test", r"metriques"],
    # engineering
    "Docker": [r"docker", r"conteneurs?"],
    "Kubernetes": [r"kubernetes", r"k8s"],
    "Git": [r"git", r"github", r"gitlab"],
    "CI/CD": [r"ci/cd", r"integration continue", r"github actions", r"jenkins"],
    "API / FastAPI": [r"fastapi", r"api rest", r"apis?\b", r"flask", r"django"],
    "Cloud AWS": [r"aws", r"amazon web services", r"sagemaker", r"s3"],
    "Cloud Azure": [r"azure"],
    "Cloud GCP": [r"gcp", r"google cloud", r"vertex ai"],
    "Tests logiciels": [r"pytest", r"tests? unitaires?", r"unit tests?"],
    # BI
    "Power BI": [r"power ?bi"],
    "Tableau": [r"tableau(?=\s?(,|/|\)|$)|\s(software|desktop|server|et|ou)\b)"],
    "Excel": [r"excel"],
    "Data visualisation": [
        r"data ?vi[sz]",
        r"visualisation de donnees",
        r"dashboards?",
        r"tableaux? de bord",
        r"matplotlib",
        r"plotly",
        r"streamlit",
    ],
    # languages spoken
    "Anglais": [r"anglais", r"english"],
}


@cache
def _pattern(name: str) -> re.Pattern:
    return re.compile("|".join(rf"(?<![\w+]){p}(?![\w+])" for p in SKILLS[name]))


# Using a tool shows the broader skill: a CV citing scikit-learn shows machine learning.
IMPLIES: dict[str, list[str]] = {
    "Scikit-learn": ["Machine learning"],
    "XGBoost / LightGBM": ["Machine learning"],
    "PyTorch": ["Deep learning", "Machine learning"],
    "TensorFlow / Keras": ["Deep learning", "Machine learning"],
    "Deep learning": ["Machine learning"],
    "Hugging Face / Transformers": ["NLP", "Deep learning", "Machine learning"],
    "RAG": ["LLM / IA générative"],
    "LangChain / LlamaIndex": ["LLM / IA générative"],
    "Agents IA": ["LLM / IA générative"],
    "Pandas": ["Python"],
    "NumPy": ["Python"],
    "Airflow": ["ETL / pipelines"],
    "dbt": ["ETL / pipelines", "SQL"],
    "PostgreSQL": ["SQL"],
    "Power BI": ["Data visualisation"],
    "Tableau": ["Data visualisation"],
}


def find_skills(text: str, implied: bool = False) -> list[str]:
    """Skills named in the text; with `implied`, also those its tools demonstrate (for a CV, not an offer)."""
    t = fold(text)
    found = {name for name in SKILLS if _pattern(name).search(t)}
    if implied:
        found |= {broader for name in list(found) for broader in IMPLIES.get(name, [])}
    return [name for name in SKILLS if name in found]
