CREATE TABLE excavation_sites (
    code text PRIMARY KEY, site_label text NOT NULL,
    sending_museum text NOT NULL, receiving_museum text NOT NULL,
    CHECK(sending_museum<>receiving_museum)
);
CREATE TABLE findspots (
    site text NOT NULL REFERENCES excavation_sites(code), code text NOT NULL,
    grid_label text NOT NULL, PRIMARY KEY(site,code)
);
CREATE TABLE source_imprints (
    code text PRIMARY KEY, site text NOT NULL, findspot text NOT NULL,
    source_seal text NOT NULL UNIQUE,
    mark_group text NOT NULL CHECK(mark_group IN ('wedge','ring','meander')),
    FOREIGN KEY(site,findspot) REFERENCES findspots(site,code)
);
CREATE TABLE excavation_handovers (
    ref text PRIMARY KEY, original text NOT NULL REFERENCES source_imprints(code),
    site text NOT NULL, findspot text NOT NULL,
    custody_receipt text NOT NULL UNIQUE, checked_by text NOT NULL REFERENCES users(username),
    FOREIGN KEY(site,findspot) REFERENCES findspots(site,code)
);
