"""Keep the site usage counters in their own database.

db.sqlite3 holds the GRAND data and is replaced wholesale when the data is
updated. The counters live in stats.sqlite3 (DATABASES['stats']) so that a data
update can never reset them. Create that database once with:

    python manage.py migrate --database=stats
"""

STATS_DB = 'stats'
STATS_MODELS = {'usagecounter'}


def _is_stats_model(app_label, model_name):
    return app_label == 'grandapp' and model_name in STATS_MODELS


class StatsRouter:
    def db_for_read(self, model, **hints):
        if _is_stats_model(model._meta.app_label, model._meta.model_name):
            return STATS_DB
        return None

    def db_for_write(self, model, **hints):
        return self.db_for_read(model, **hints)

    def allow_relation(self, obj1, obj2, **hints):
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == STATS_DB:
            return _is_stats_model(app_label, model_name)
        if _is_stats_model(app_label, model_name):
            return False
        return None
