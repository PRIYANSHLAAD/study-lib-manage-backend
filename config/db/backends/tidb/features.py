from django.db.backends.mysql.features import (
    DatabaseFeatures as MySQLDatabaseFeatures,
)


class DatabaseFeatures(MySQLDatabaseFeatures):
    @property
    def minimum_database_version(self):
        return (5, 7, 25)
