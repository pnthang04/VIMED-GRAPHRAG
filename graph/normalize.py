from graph.schema import Entity

ALIASES = {"high blood pressure": "hypertension", "heart attack": "myocardial infarction"}


def normalize(entity: Entity) -> Entity:
    name = " ".join(entity.name.lower().split())
    return Entity(ALIASES.get(name, name), entity.type)
