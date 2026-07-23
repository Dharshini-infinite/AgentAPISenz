"""Database registry: maps a canonical database name to the packages,
connection-string shape, and "family" (relational vs document) needed to
wire it up for a given target language. Adding a new database means adding
one entry here, not touching the generators.
"""

DB_ALIASES = {
    "postgres": "postgres", "postgresql": "postgres", "psql": "postgres",
    "mysql": "mysql", "mariadb": "mysql",
    "sqlserver": "sqlserver", "mssql": "sqlserver", "sql server": "sqlserver",
    "sqlite": "sqlite", "sqlite3": "sqlite",
    "mongodb": "mongodb", "mongo": "mongodb",
}

RELATIONAL = "relational"
DOCUMENT = "document"

DB_PROFILES = {
    ("python", "postgres"): {
        "family": RELATIONAL,
        "packages": ["psycopg2-binary==2.9.9"],
        "dialect": "postgresql+psycopg2",
        "env_var": "POSTGRES_CONNECTION_STRING",
        "default_local": "postgresql+psycopg2://postgres:postgres@localhost:5432/app",
    },
    ("python", "mysql"): {
        "family": RELATIONAL,
        "packages": ["pymysql==1.1.1"],
        "dialect": "mysql+pymysql",
        "env_var": "MYSQL_CONNECTION_STRING",
        "default_local": "mysql+pymysql://root:root@localhost:3306/app",
    },
    ("python", "sqlserver"): {
        "family": RELATIONAL,
        "packages": ["pyodbc==5.1.0"],
        "dialect": "mssql+pyodbc",
        "env_var": "SQLSERVER_CONNECTION_STRING",
        "default_local": "mssql+pyodbc://sa:YourPassword1@localhost:1433/app?driver=ODBC+Driver+17+for+SQL+Server",
    },
    ("python", "sqlite"): {
        "family": RELATIONAL,
        "packages": [],
        "dialect": "sqlite",
        "env_var": "SQLITE_CONNECTION_STRING",
        "default_local": "sqlite:///./app.db",
    },
    ("python", "mongodb"): {
        "family": DOCUMENT,
        "packages": ["pymongo==4.8.0"],
        "env_var": "MONGODB_CONNECTION_STRING",
        "default_local": "mongodb://localhost:27017",
    },

    ("dotnet", "postgres"): {
        "family": RELATIONAL,
        "nuget": [("Npgsql.EntityFrameworkCore.PostgreSQL", "8.0.4")],
        "use_method": "UseNpgsql",
        "env_var": "POSTGRES_CONNECTION_STRING",
        "default_local": "Host=localhost;Database=app;Username=postgres;Password=postgres",
    },
    ("dotnet", "mysql"): {
        "family": RELATIONAL,
        "nuget": [("Pomelo.EntityFrameworkCore.MySql", "8.0.2")],
        "use_method": "UseMySql",
        "env_var": "MYSQL_CONNECTION_STRING",
        "default_local": "Server=localhost;Database=app;User=root;Password=root",
    },
    ("dotnet", "sqlserver"): {
        "family": RELATIONAL,
        "nuget": [("Microsoft.EntityFrameworkCore.SqlServer", "8.0.6")],
        "use_method": "UseSqlServer",
        "env_var": "SQLSERVER_CONNECTION_STRING",
        "default_local": "Server=localhost;Database=app;User Id=sa;Password=YourPassword1;TrustServerCertificate=True",
    },
    ("dotnet", "sqlite"): {
        "family": RELATIONAL,
        "nuget": [("Microsoft.EntityFrameworkCore.Sqlite", "8.0.6")],
        "use_method": "UseSqlite",
        "env_var": "SQLITE_CONNECTION_STRING",
        "default_local": "Data Source=app.db",
    },
    ("dotnet", "mongodb"): {
        "family": DOCUMENT,
        "nuget": [("MongoDB.Driver", "2.27.0")],
        "env_var": "MONGODB_CONNECTION_STRING",
        "default_local": "mongodb://localhost:27017",
    },
}


class UnsupportedDatabaseError(ValueError):
    pass


def resolve_database(raw_value) -> str:
    key = str(raw_value or "").strip().lower()
    return DB_ALIASES.get(key, "sqlite")


def get_db_profile(language: str, database: str) -> dict:
    profile = DB_PROFILES.get((language, database))
    if profile is None:
        raise UnsupportedDatabaseError(
            "Database '" + database + "' is not supported for language '" + language + "'"
        )
    return profile
