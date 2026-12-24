from dataclasses import dataclass

TYPES = frozenset({"disease", "symptom", "risk_factor", "test", "drug_class", "treatment", "complication", "body_part", "other"})
# relation -> direction, shown to the model and enforced on its output
RELATIONS = {
    "has_symptom": "disease -> symptom",
    "has_risk_factor": "disease -> cause or risk factor",
    "diagnosed_by": "disease -> test",
    "treated_by": "disease -> treatment or drug class",
    "has_complication": "disease -> complication",
    "affects": "disease -> body part",
    "is_a": "disease or subtype -> broader category",
}
# entity types a relation may point to; the subject is always a disease (or untyped)
OBJECT_TYPES = {
    "has_symptom": {"symptom", "complication"},
    "has_risk_factor": {"risk_factor", "disease", "symptom", "other"},
    "diagnosed_by": {"test"},
    "treated_by": {"treatment", "drug_class"},
    "has_complication": {"complication", "disease", "symptom"},
    "affects": {"body_part"},
    "is_a": {"disease", "other"},
}
# type given to an object that NER missed but that appears in the passage
IMPLIED_TYPE = {
    "has_symptom": "symptom",
    "has_risk_factor": "risk_factor",
    "diagnosed_by": "test",
    "treated_by": "treatment",
    "has_complication": "complication",
    "affects": "body_part",
    "is_a": "other",
}
SUBJECT_TYPES = {"disease", "other"}


@dataclass(frozen=True)
class Entity:
    name: str
    type: str

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip() or self.type not in TYPES:
            raise ValueError("Invalid entity")


@dataclass(frozen=True)
class Relation:
    src: Entity
    dst: Entity
    relation: str
    evidence_text: str

    def __post_init__(self):
        if not all(isinstance(x, str) and x.strip() for x in (self.relation, self.evidence_text)):
            raise ValueError("Invalid relation")


def parse_graph(data):
    if not isinstance(data, dict) or set(data) != {"entities", "relations"}:
        raise ValueError("Expected entities and relations")
    if not isinstance(data["entities"], list) or not isinstance(data["relations"], list):
        raise ValueError("Expected arrays")
    entities = [Entity(**item) for item in data["entities"]]
    relations = []
    for item in data["relations"]:
        if not isinstance(item, dict) or set(item) != {"src", "dst", "relation", "evidence_text"}:
            raise ValueError("Invalid relation fields")
        src, dst = item["src"], item["dst"]
        if not all(type(i) is int and 0 <= i < len(entities) for i in (src, dst)):
            raise ValueError("Invalid entity index")
        relations.append(Relation(entities[src], entities[dst], item["relation"], item["evidence_text"]))
    return entities, relations
