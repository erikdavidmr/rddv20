def migrate(cr, version):
    cr.execute("ALTER TABLE rdd_cash_incident ADD COLUMN IF NOT EXISTS payment_method_name varchar DEFAULT ''")
    cr.execute("UPDATE rdd_cash_incident SET payment_method_name = '' WHERE payment_method_name IS NULL")
    cr.execute("ALTER TABLE rdd_cash_incident DROP CONSTRAINT IF EXISTS rdd_cash_incident_kind_once")
