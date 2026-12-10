def migrate(cr, version):
    # Keep the previous manual stage before state becomes the effective
    # status derived from the manual workflow and the bank applications.
    cr.execute("ALTER TABLE rdd_cash_incident ADD COLUMN IF NOT EXISTS workflow_state varchar")
    cr.execute("UPDATE rdd_cash_incident SET workflow_state = state WHERE workflow_state IS NULL")
