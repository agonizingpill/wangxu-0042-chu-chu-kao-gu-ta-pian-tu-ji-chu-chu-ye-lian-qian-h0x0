CREATE TABLE provenance_signatures (
    dossier text NOT NULL REFERENCES rubbing_dossiers(code),
    desk text NOT NULL CHECK(desk IN ('sender','receiver')),
    institution text NOT NULL, user_name text NOT NULL REFERENCES users(username),
    note_ref text NOT NULL UNIQUE,
    PRIMARY KEY(dossier,desk), UNIQUE(dossier,user_name)
);
CREATE TABLE provenance_pages (
    dossier text PRIMARY KEY REFERENCES rubbing_dossiers(code),
    page_ref text NOT NULL UNIQUE,
    handover_ref text NOT NULL REFERENCES excavation_handovers(ref),
    source_seal text NOT NULL,
    descriptor_digest text NOT NULL CHECK(length(descriptor_digest)=64),
    finalized_by text NOT NULL REFERENCES users(username)
);
