CREATE TABLE known_mark_descriptors (
    ref text PRIMARY KEY, site text NOT NULL REFERENCES excavation_sites(code),
    mark_group text NOT NULL CHECK(mark_group IN ('wedge','ring','meander')),
    strokes integer NOT NULL CHECK(strokes>=1), roundness double precision NOT NULL CHECK(roundness BETWEEN 0 AND 1),
    spacing_mm double precision NOT NULL CHECK(spacing_mm>0), forks integer NOT NULL CHECK(forks>=0)
);
CREATE TABLE rubbing_dossiers (
    code text PRIMARY KEY, original text NOT NULL REFERENCES source_imprints(code),
    site text NOT NULL, findspot text NOT NULL,
    cabinet_ref text NOT NULL UNIQUE, photo_digest text NOT NULL UNIQUE CHECK(length(photo_digest)=64),
    strokes integer NOT NULL CHECK(strokes>=1), roundness double precision NOT NULL CHECK(roundness BETWEEN 0 AND 1),
    spacing_mm double precision NOT NULL CHECK(spacing_mm>0), forks integer NOT NULL CHECK(forks>=0),
    transfer_ref text REFERENCES excavation_handovers(ref),
    state text NOT NULL DEFAULT 'classifying' CHECK(state IN ('classifying','review','signed')),
    FOREIGN KEY(site,findspot) REFERENCES findspots(site,code)
);
CREATE TABLE provenance_predictions (
    dossier text PRIMARY KEY REFERENCES rubbing_dossiers(code),
    predicted_group text NOT NULL CHECK(predicted_group IN ('wedge','ring','meander')),
    confidence double precision NOT NULL CHECK(confidence BETWEEN 0 AND 1),
    axes double precision[] NOT NULL CHECK(cardinality(axes)=2),
    reference_count smallint NOT NULL CHECK(reference_count>=15),
    training_digest text NOT NULL CHECK(length(training_digest)=64)
);
