CREATE INDEX outbox_quarantined ON outbox(id) WHERE topic='outbox.invalid';
