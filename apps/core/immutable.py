"""
Enregistrements immuables (append-only) : écritures comptables et journal
d'audit. Une ligne créée ne peut plus être modifiée ni supprimée par l'ORM.
En PostgreSQL, un trigger interdit aussi UPDATE/DELETE au niveau SQL
(voir les migrations) : même un accès direct à la base ne peut pas réécrire
l'historique sans laisser de trace.
"""

from django.db import models


class ImmutableRecordError(Exception):
    """Tentative de modification d'un enregistrement immuable."""


class ImmutableQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableRecordError("Enregistrements immuables : mise à jour interdite.")

    def delete(self):
        raise ImmutableRecordError("Enregistrements immuables : suppression interdite.")


class ImmutableModel(models.Model):
    objects = ImmutableQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError(f"{type(self).__name__} est immuable : modification interdite.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError(f"{type(self).__name__} est immuable : suppression interdite.")


def immutable_trigger_sql(table: str) -> tuple[str, str]:
    """SQL PostgreSQL (création, suppression) du trigger d'immuabilité."""
    fn = f"{table}_immutable"
    create = f"""
        CREATE OR REPLACE FUNCTION {fn}() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'Table {table} immuable : % interdit', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        DROP TRIGGER IF EXISTS {fn}_trg ON {table};
        CREATE TRIGGER {fn}_trg BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION {fn}();
    """
    drop = f"DROP TRIGGER IF EXISTS {fn}_trg ON {table}; DROP FUNCTION IF EXISTS {fn}();"
    return create, drop


def make_trigger_operation(table: str):
    """Opération de migration qui n'agit que sous PostgreSQL."""
    from django.db import migrations

    create_sql, drop_sql = immutable_trigger_sql(table)

    def forwards(apps, schema_editor):
        if schema_editor.connection.vendor == "postgresql":
            schema_editor.execute(create_sql)

    def backwards(apps, schema_editor):
        if schema_editor.connection.vendor == "postgresql":
            schema_editor.execute(drop_sql)

    return migrations.RunPython(forwards, backwards)
