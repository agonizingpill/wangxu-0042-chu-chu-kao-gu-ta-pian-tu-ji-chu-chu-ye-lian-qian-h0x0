-- 巡展借参考图记：借单、借项、留馆重判记录与联签停签
-- 任务规则：借单写件数；按展陈价值圈选备选；每类留馆至少五枚；
-- 借足才发；同一枚图记同时只借给一家；借出后用留馆图记重判待签拓片，
-- 过不了原门槛者暂停联签；归还后按当时在馆图记再判。

ALTER TABLE known_mark_descriptors
    ADD COLUMN IF NOT EXISTS exhibition_value double precision NOT NULL DEFAULT 0
    CHECK (exhibition_value >= 0);

CREATE TABLE loan_orders (
    code text PRIMARY KEY,
    site text NOT NULL REFERENCES excavation_sites(code),
    borrower text NOT NULL,
    requested_count integer NOT NULL CHECK (requested_count > 0),
    status text NOT NULL DEFAULT 'issued'
        CHECK (status IN ('issued', 'returned', 'cancelled')),
    rationale text NOT NULL DEFAULT '',
    selection jsonb NOT NULL DEFAULT '{}'::jsonb,
    note text,
    created_by text NOT NULL REFERENCES users(username),
    returned_by text REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    issued_at timestamptz NOT NULL DEFAULT now(),
    returned_at timestamptz
);
CREATE INDEX loan_orders_site_idx ON loan_orders(site, created_at DESC);
CREATE INDEX loan_orders_status_idx ON loan_orders(status);

CREATE TABLE loan_items (
    loan_code text NOT NULL REFERENCES loan_orders(code) ON DELETE CASCADE,
    ref text NOT NULL REFERENCES known_mark_descriptors(ref),
    mark_group text NOT NULL CHECK (mark_group IN ('wedge', 'ring', 'meander')),
    exhibition_value double precision NOT NULL CHECK (exhibition_value >= 0),
    rank integer NOT NULL CHECK (rank >= 1),
    returned_at timestamptz,
    PRIMARY KEY (loan_code, ref)
);
-- 同一枚参考图记在未归还前只能借给一家：两馆同时提交借单时由该索引兜底
CREATE UNIQUE INDEX loan_items_active_ref_uidx
    ON loan_items(ref) WHERE returned_at IS NULL;
CREATE INDEX loan_items_ref_idx ON loan_items(ref);
CREATE INDEX loan_items_loan_active_idx ON loan_items(loan_code) WHERE returned_at IS NULL;

-- 每次用“当时在馆图记”对拓片做的重判都留痕；借前判分记录不在此表，
-- 不能用来解除停签。
CREATE TABLE loan_rejudgements (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    loan_code text REFERENCES loan_orders(code) ON DELETE CASCADE,
    dossier text NOT NULL REFERENCES rubbing_dossiers(code) ON DELETE CASCADE,
    phase text NOT NULL CHECK (phase IN ('issue', 'return', 'manual')),
    passed boolean NOT NULL,
    required_group text NOT NULL CHECK (required_group IN ('wedge', 'ring', 'meander')),
    predicted_group text NOT NULL CHECK (predicted_group IN ('wedge', 'ring', 'meander')),
    confidence double precision NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    threshold double precision NOT NULL DEFAULT 0.65 CHECK (threshold BETWEEN 0 AND 1),
    tray_size integer NOT NULL CHECK (tray_size >= 1),
    tray_digest text NOT NULL CHECK (length(tray_digest) = 64),
    reason text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX loan_rejudgements_dossier_idx ON loan_rejudgements(dossier, created_at DESC);
CREATE INDEX loan_rejudgements_loan_idx ON loan_rejudgements(loan_code, id);

-- 联签停签台账：存在 lifted_at IS NULL 的记录时，出处页两馆签名一律拒绝。
CREATE TABLE signing_holds (
    dossier text PRIMARY KEY REFERENCES rubbing_dossiers(code) ON DELETE CASCADE,
    loan_code text REFERENCES loan_orders(code) ON DELETE SET NULL,
    reason text NOT NULL,
    required_group text NOT NULL CHECK (required_group IN ('wedge', 'ring', 'meander')),
    predicted_group text NOT NULL CHECK (predicted_group IN ('wedge', 'ring', 'meander')),
    confidence double precision NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    threshold double precision NOT NULL DEFAULT 0.65 CHECK (threshold BETWEEN 0 AND 1),
    tray_size integer NOT NULL CHECK (tray_size >= 1),
    tray_digest text NOT NULL CHECK (length(tray_digest) = 64),
    created_at timestamptz NOT NULL DEFAULT now(),
    lifted_at timestamptz,
    lift_reason text
);
CREATE INDEX signing_holds_active_idx ON signing_holds(dossier) WHERE lifted_at IS NULL;
