"""Classify graphical measurements and project them onto two discriminant axes."""
from hashlib import sha256
import json

from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

from core.errors import DomainError

FEATURES=("strokes","roundness","spacing_mm","forks")


def project(rows,sample):
    x=[[row[k] for k in FEATURES] for row in rows]
    y=[row["mark_group"] for row in rows]
    model=LinearDiscriminantAnalysis(n_components=2)
    model.fit(x,y)
    point=[[sample[k] for k in FEATURES]]
    probability=model.predict_proba(point)[0]
    index=int(probability.argmax())
    axes=model.transform(point)[0].astype(float).tolist()
    if len(axes)!=2:
        raise DomainError(409,"Site marks do not support two independent discriminant axes")
    digest=sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return str(model.classes_[index]),float(probability[index]),axes,digest
