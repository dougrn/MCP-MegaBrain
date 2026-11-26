"""SQLite database manager with FTS5 search for MegaBrain."""

import re
import sqlite3
from pathlib import Path
from typing import Optional, Union

from megabrain.config import get_db_path
from megabrain.models import (
    ConsultationResult,
    Experience,
    GoldenPattern,
    MandatorySpec,
    Rule,
    current_iso_time,
)


# Common noise words in English and Portuguese to filter from FTS queries
STOPWORDS = {
    # English
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "when", "at", "by",
    "for", "with", "about", "against", "between", "into", "through", "during", "before",
    "after", "above", "below", "to", "from", "up", "down", "in", "out", "on", "off",
    "over", "under", "again", "further", "once", "here", "there", "all", "any",
    "both", "each", "few", "more", "most", "other", "some", "such", "no", "nor", "not",
    "only", "own", "same", "so", "than", "too", "very", "can", "will", "just", "should",
    "now", "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "doing", "how", "what", "why", "where", "which", "who", "whom",
    "this", "that", "these", "those", "am",
    # Portuguese
    "de", "a", "o", "que", "e", "do", "da", "em", "um", "para", "com", "nao", "não",
    "uma", "os", "no", "se", "na", "por", "mais", "as", "dos", "como", "mas", "ao",
    "ele", "das", "seu", "sua", "ou", "quando", "muito", "nos", "ja", "já", "eu",
    "tambem", "também", "so", "só", "pelo", "pela", "ate", "até", "isso", "ela",
    "entre", "depois", "sem", "mesmo", "aos", "seus", "quem", "nas", "me", "esse",
    "eles", "voce", "você", "essa", "num", "nem", "suas", "meu", "minha", "onde",
    "numa", "pelas", "elas", "qual", "pelos", "nós", "lhe", "deles", "essas", "esses",
    "este", "dele", "tu", "te", "voces", "vocês", "lhes", "meus", "minhas",
}


def normalize_project(project: Optional[str]) -> str:
    """
    Normalize project identifiers.
    Handles 'dougrn/ldg' -> 'ldg', 'C:\\path\\to\\LDG' -> 'ldg', 'LDG ' -> 'ldg'.
    Defaults to 'global' if empty or None.
    """
    if not project or not project.strip():
        return "global"
    p = project.strip().lower()
    if p in ("all", "global"):
        return p
    p = p.replace("\\", "/")
    segments = [s for s in p.split("/") if s]
    return segments[-1] if segments else "global"


def normalize_model(model: Optional[str]) -> str:
    """
    Normalize model identifiers.
    Handles 'Claude-3.5-Sonnet' -> 'claude-3.5-sonnet', None/empty/'all' -> 'all'.
    """
    if not model or not model.strip():
        return "all"
    m = model.strip().lower()
    return m if m not in ("none", "null") else "all"


class MegaBrainDB:
    """Encapsulates all SQLite storage, FTS5 indexing, and consultation logic."""

    def __init__(self, db_path: Optional[Union[str, Path]] = None):
        if db_path == ":memory:" or (isinstance(db_path, Path) and str(db_path) == ":memory:"):
            self.db_path = Path(":memory:")
            self._is_memory = True
            self._mem_conn = sqlite3.connect(":memory:")
            self._mem_conn.row_factory = sqlite3.Row
            self._mem_conn.execute("PRAGMA foreign_keys=ON;")
        else:
            self.db_path = Path(db_path) if db_path else get_db_path()
            self._is_memory = False
            self._mem_conn = None
        self._init_db()

    def get_connection(self) -> sqlite3.Connection:
        """Create and configure a SQLite connection."""
        if self._is_memory and self._mem_conn is not None:
            return self._mem_conn
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_db(self) -> None:
        """Create tables and FTS5 indexes if they do not exist."""
        with self.get_connection() as conn:
            # 1. Rules table
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project TEXT NOT NULL DEFAULT 'global',
                    model TEXT NOT NULL DEFAULT 'all',
                    category TEXT NOT NULL DEFAULT 'general',
                    rule TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'CRITICAL',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_rules_project ON rules(project);")

            # 2. Mandatory specs table
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS mandatory_specs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project TEXT NOT NULL DEFAULT 'global',
                    trigger_pattern TEXT NOT NULL,
                    spec_path TEXT NOT NULL,
                    instruction TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_specs_project ON mandatory_specs(project);")

            # 3. Golden patterns table
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS golden_patterns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project TEXT NOT NULL DEFAULT 'global',
                    model TEXT NOT NULL DEFAULT 'all',
                    context TEXT NOT NULL,
                    title TEXT NOT NULL,
                    code_snippet TEXT NOT NULL,
                    explanation TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_patterns_project ON golden_patterns(project);")

            # FTS5 for golden patterns
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS golden_patterns_fts USING fts5(
                    context,
                    title,
                    explanation,
                    content='golden_patterns',
                    content_rowid='id'
                );
                """
            )

            # Triggers for golden_patterns_fts sync
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS golden_patterns_ai AFTER INSERT ON golden_patterns BEGIN
                    INSERT INTO golden_patterns_fts(rowid, context, title, explanation)
                    VALUES (new.id, new.context, new.title, new.explanation);
                END;
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS golden_patterns_ad AFTER DELETE ON golden_patterns BEGIN
                    INSERT INTO golden_patterns_fts(golden_patterns_fts, rowid, context, title, explanation)
                    VALUES ('delete', old.id, old.context, old.title, old.explanation);
                END;
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS golden_patterns_au AFTER UPDATE ON golden_patterns BEGIN
                    INSERT INTO golden_patterns_fts(golden_patterns_fts, rowid, context, title, explanation)
                    VALUES ('delete', old.id, old.context, old.title, old.explanation);
                    INSERT INTO golden_patterns_fts(rowid, context, title, explanation)
                    VALUES (new.id, new.context, new.title, new.explanation);
                END;
                """
            )

            # 4. Experiences (traps & fixes)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS experiences (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project TEXT NOT NULL DEFAULT 'global',
                    model TEXT NOT NULL DEFAULT 'all',
                    context TEXT NOT NULL,
                    what_failed TEXT NOT NULL,
                    fix_applied TEXT NOT NULL,
                    recurrence_count INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_experiences_project ON experiences(project);")

            # FTS5 for experiences
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS experiences_fts USING fts5(
                    context,
                    what_failed,
                    fix_applied,
                    content='experiences',
                    content_rowid='id'
                );
                """
            )

            # Triggers for experiences_fts sync
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS experiences_ai AFTER INSERT ON experiences BEGIN
                    INSERT INTO experiences_fts(rowid, context, what_failed, fix_applied)
                    VALUES (new.id, new.context, new.what_failed, new.fix_applied);
                END;
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS experiences_ad AFTER DELETE ON experiences BEGIN
                    INSERT INTO experiences_fts(experiences_fts, rowid, context, what_failed, fix_applied)
                    VALUES ('delete', old.id, old.context, old.what_failed, old.fix_applied);
                END;
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS experiences_au AFTER UPDATE ON experiences BEGIN
                    INSERT INTO experiences_fts(experiences_fts, rowid, context, what_failed, fix_applied)
                    VALUES ('delete', old.id, old.context, old.what_failed, old.fix_applied);
                    INSERT INTO experiences_fts(rowid, context, what_failed, fix_applied)
                    VALUES (new.id, new.context, new.what_failed, new.fix_applied);
                END;
                """
            )

            # Schema migration: ensure 'model' column and its index exist for all databases
            for tbl in ("rules", "golden_patterns", "experiences"):
                col_names = [r["name"] for r in conn.execute(f"PRAGMA table_info({tbl});").fetchall()]
                if "model" not in col_names:
                    conn.execute(f"ALTER TABLE {tbl} ADD COLUMN model TEXT NOT NULL DEFAULT 'all';")
                conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{tbl}_model ON {tbl}(model);")

    # ==========================
    # Rules CRUD
    # ==========================

    def add_rule(
        self,
        rule: str,
        category: str = "general",
        project: str = "global",
        severity: str = "CRITICAL",
        model: str = "all",
    ) -> Rule:
        """Add a new rule or constraint."""
        now = current_iso_time()
        project = normalize_project(project)
        m = normalize_model(model)
        with self.get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO rules (project, model, category, rule, severity, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (project, m, category.strip().lower(), rule.strip(), severity.upper(), now, now),
            )
            return Rule(
                id=cursor.lastrowid,
                project=project,
                model=m,
                category=category.strip().lower(),
                rule=rule.strip(),
                severity=severity.upper(),
                created_at=now,
                updated_at=now,
            )

    def list_rules(self, project: Optional[str] = None, model: Optional[str] = None) -> list[Rule]:
        """List rules, optionally filtered by project or including global, and optionally filtered by model."""
        with self.get_connection() as conn:
            query_conditions = []
            params = []

            # Project filter
            if project and project != "all":
                p = normalize_project(project)
                raw = project.strip().lower()
                query_conditions.append("(project = ? OR project = ? OR project = 'global')")
                params.extend([p, raw])

            # Model filter (if specified: 'all' returns 'all', specific model returns 'all' OR specific)
            if model is not None and model != "*":
                m = normalize_model(model)
                if m == "all":
                    query_conditions.append("(model = 'all')")
                else:
                    query_conditions.append("(model = 'all' OR model = ?)")
                    params.append(m)

            where_clause = f"WHERE {' AND '.join(query_conditions)}" if query_conditions else ""
            
            order_clause = """
                ORDER BY 
                    CASE severity 
                        WHEN 'CRITICAL' THEN 1 
                        WHEN 'HIGH' THEN 2 
                        WHEN 'MEDIUM' THEN 3 
                        ELSE 4 
                    END, id ASC
            """
            if model and normalize_model(model) != "all":
                m = normalize_model(model)
                order_clause = f"""
                    ORDER BY 
                        CASE WHEN model = '{m}' THEN 0 ELSE 1 END ASC,
                        CASE severity 
                            WHEN 'CRITICAL' THEN 1 
                            WHEN 'HIGH' THEN 2 
                            WHEN 'MEDIUM' THEN 3 
                            ELSE 4 
                        END, id ASC
                """

            sql = f"SELECT * FROM rules {where_clause} {order_clause}"
            rows = conn.execute(sql, params).fetchall()
            return [Rule(**dict(row)) for row in rows]

    def delete_rule(self, rule_id: int) -> bool:
        """Delete a rule by ID."""
        with self.get_connection() as conn:
            cursor = conn.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
            return cursor.rowcount > 0

    # ==========================
    # Mandatory Specs CRUD
    # ==========================

    def add_spec(self, spec_path: str, trigger_pattern: str, instruction: str = "", project: str = "global") -> MandatorySpec:
        """Register a specification that must be read before performing tasks matching trigger_pattern."""
        now = current_iso_time()
        project = normalize_project(project)
        instruction = instruction.strip() or f"You must read {spec_path} before generating code or plans."
        with self.get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO mandatory_specs (project, trigger_pattern, spec_path, instruction, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (project, trigger_pattern.strip().lower(), spec_path.strip(), instruction, now),
            )
            return MandatorySpec(
                id=cursor.lastrowid,
                project=project,
                trigger_pattern=trigger_pattern.strip().lower(),
                spec_path=spec_path.strip(),
                instruction=instruction,
                created_at=now,
            )

    def list_specs(self, project: Optional[str] = None) -> list[MandatorySpec]:
        """List mandatory specs."""
        with self.get_connection() as conn:
            if project and project != "all":
                p = normalize_project(project)
                raw = project.strip().lower()
                rows = conn.execute(
                    "SELECT * FROM mandatory_specs WHERE project = ? OR project = ? OR project = 'global' ORDER BY id ASC",
                    (p, raw),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM mandatory_specs ORDER BY id ASC").fetchall()
            return [MandatorySpec(**dict(row)) for row in rows]

    def delete_spec(self, spec_id: int) -> bool:
        """Delete a mandatory spec by ID."""
        with self.get_connection() as conn:
            cursor = conn.execute("DELETE FROM mandatory_specs WHERE id = ?", (spec_id,))
            return cursor.rowcount > 0

    # ==========================
    # Golden Patterns CRUD
    # ==========================

    def add_golden_pattern(
        self,
        title: str,
        context: str,
        code_snippet: str,
        explanation: str = "",
        project: str = "global",
        model: str = "all",
    ) -> GoldenPattern:
        """Save a battle-tested code snippet that the AI must follow."""
        now = current_iso_time()
        project = normalize_project(project)
        m = normalize_model(model)
        with self.get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO golden_patterns (project, model, context, title, code_snippet, explanation, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (project, m, context.strip().lower(), title.strip(), code_snippet.strip(), explanation.strip(), now),
            )
            return GoldenPattern(
                id=cursor.lastrowid,
                project=project,
                model=m,
                context=context.strip().lower(),
                title=title.strip(),
                code_snippet=code_snippet.strip(),
                explanation=explanation.strip(),
                created_at=now,
            )

    def list_golden_patterns(self, project: Optional[str] = None, model: Optional[str] = None) -> list[GoldenPattern]:
        """List golden patterns, optionally filtered by project and model."""
        with self.get_connection() as conn:
            conditions = []
            params = []
            if project and project != "all":
                p = normalize_project(project)
                raw = project.strip().lower()
                conditions.append("(project = ? OR project = ? OR project = 'global')")
                params.extend([p, raw])

            if model is not None and model != "*":
                m = normalize_model(model)
                if m == "all":
                    conditions.append("(model = 'all')")
                else:
                    conditions.append("(model = 'all' OR model = ?)")
                    params.append(m)

            where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            sql = f"SELECT * FROM golden_patterns {where_clause} ORDER BY id ASC"
            rows = conn.execute(sql, params).fetchall()
            return [GoldenPattern(**dict(row)) for row in rows]

    def delete_golden_pattern(self, pattern_id: int) -> bool:
        """Delete a golden pattern by ID."""
        with self.get_connection() as conn:
            cursor = conn.execute("DELETE FROM golden_patterns WHERE id = ?", (pattern_id,))
            return cursor.rowcount > 0

    # ==========================
    # Experiences (Anti-Patterns & Vaccines)
    # ==========================

    def record_experience(
        self,
        context: str,
        what_failed: str,
        fix_applied: str,
        project: str = "global",
        model: str = "all",
    ) -> Experience:
        """Record a mistake/struggle and the working solution."""
        now = current_iso_time()
        project = normalize_project(project)
        m = normalize_model(model)
        ctx = context.strip().lower()
        failed = what_failed.strip()
        fix = fix_applied.strip()

        with self.get_connection() as conn:
            # Check if an experience with similar context and what_failed exists in this project and model
            existing = conn.execute(
                """
                SELECT id, recurrence_count FROM experiences 
                WHERE project = ?
                  AND context = ?
                  AND what_failed = ?
                  AND model = ?
                LIMIT 1
                """,
                (project, ctx, failed, m),
            ).fetchone()

            if existing:
                new_count = existing["recurrence_count"] + 1
                conn.execute(
                    """
                    UPDATE experiences 
                    SET recurrence_count = ?, fix_applied = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_count, fix, now, existing["id"]),
                )
                row = conn.execute("SELECT * FROM experiences WHERE id = ?", (existing["id"],)).fetchone()
                return Experience(**dict(row))

            cursor = conn.execute(
                """
                INSERT INTO experiences (project, model, context, what_failed, fix_applied, recurrence_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (project, m, ctx, failed, fix, now, now),
            )
            return Experience(
                id=cursor.lastrowid,
                project=project,
                model=m,
                context=ctx,
                what_failed=failed,
                fix_applied=fix,
                recurrence_count=1,
                created_at=now,
                updated_at=now,
            )

    def list_experiences(self, project: Optional[str] = None, model: Optional[str] = None) -> list[Experience]:
        """List recorded experiences, optionally filtered by project and model."""
        with self.get_connection() as conn:
            conditions = []
            params = []
            if project and project != "all":
                p = normalize_project(project)
                raw = project.strip().lower()
                conditions.append("(project = ? OR project = ? OR project = 'global')")
                params.extend([p, raw])

            if model is not None and model != "*":
                m = normalize_model(model)
                if m == "all":
                    conditions.append("(model = 'all')")
                else:
                    conditions.append("(model = 'all' OR model = ?)")
                    params.append(m)

            where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            sql = f"SELECT * FROM experiences {where_clause} ORDER BY recurrence_count DESC, id DESC"
            rows = conn.execute(sql, params).fetchall()
            return [Experience(**dict(row)) for row in rows]

    def delete_experience(self, exp_id: int) -> bool:
        """Delete an experience by ID."""
        with self.get_connection() as conn:
            cursor = conn.execute("DELETE FROM experiences WHERE id = ?", (exp_id,))
            return cursor.rowcount > 0

    # ==========================
    # Full-Text Search Helpers
    # ==========================

    def _sanitize_fts_query(self, query: str) -> str:
        """Clean and extract meaningful alphanumeric search tokens for FTS5, filtering stopwords."""
        raw_tokens = re.findall(r"\w+", query)
        if not raw_tokens:
            return ""
        # Filter out stopwords and 1-letter noise tokens
        meaningful = [t for t in raw_tokens if len(t) > 1 and t.lower() not in STOPWORDS]
        tokens = meaningful if meaningful else [t for t in raw_tokens if len(t) > 1]
        if not tokens:
            return ""
        return " OR ".join(tokens)

    def search_experiences(
        self,
        query: str,
        project: str = "global",
        model: str = "all",
        limit: int = 5,
    ) -> list[Experience]:
        """Search experiences using FTS5 with column weights, project affinity, model affinity, and adaptive relevance filtering."""
        p = normalize_project(project)
        m = normalize_model(model)
        fts_query = self._sanitize_fts_query(query)
        if not fts_query:
            return []

        with self.get_connection() as conn:
            try:
                # Column weights: context (10.0), what_failed (2.0), fix_applied (0.5)
                # Prioritize project-specific and model-specific matches
                rows = conn.execute(
                    """
                    SELECT e.*, bm25(experiences_fts, 10.0, 2.0, 0.5) as rank
                    FROM experiences e
                    JOIN experiences_fts fts ON e.id = fts.rowid
                    WHERE experiences_fts MATCH ?
                      AND (e.project = ? OR e.project = 'global')
                      AND (? = 'all' OR e.model = 'all' OR e.model = ?)
                    ORDER BY 
                        CASE 
                            WHEN ? != 'all' AND e.model = ? THEN 0 
                            WHEN e.model = 'all' THEN 1 
                            ELSE 2 
                        END ASC,
                        CASE WHEN e.project = ? THEN 0 ELSE 1 END ASC,
                        rank ASC,
                        e.recurrence_count DESC
                    LIMIT ?
                    """,
                    (fts_query, p, m, m, m, m, p, limit * 2),
                ).fetchall()
                if rows:
                    best_rank = rows[0]["rank"]
                    # Adaptive cutoff: filter out noise matches (rank close to 0 or much worse than top match)
                    threshold = min(-0.4, best_rank * 0.3) if best_rank < -1.0 else best_rank * 0.6
                    filtered = [Experience(**dict(r)) for r in rows if r["rank"] <= threshold][:limit]
                    if filtered:
                        return filtered
                    return [Experience(**dict(rows[0]))]
            except sqlite3.OperationalError:
                pass

            # Fallback to LIKE if FTS query syntax error
            tokens = [t.lower() for t in re.findall(r"\w+", query) if len(t) > 2 and t.lower() not in STOPWORDS]
            if not tokens:
                tokens = [t.lower() for t in re.findall(r"\w+", query) if len(t) > 2]
            if not tokens:
                return []
            clauses = ["(context LIKE ? OR what_failed LIKE ? OR fix_applied LIKE ?)" for _ in tokens]
            params = []
            for t in tokens:
                params.extend([f"%{t}%", f"%{t}%", f"%{t}%"])
            params.extend([p, m, m, m, m, p, limit])

            sql = f"""
                SELECT * FROM experiences
                WHERE ({" OR ".join(clauses)})
                  AND (project = ? OR project = 'global')
                  AND (? = 'all' OR model = 'all' OR model = ?)
                ORDER BY 
                    CASE 
                        WHEN ? != 'all' AND model = ? THEN 0 
                        WHEN model = 'all' THEN 1 
                        ELSE 2 
                    END ASC,
                    CASE WHEN project = ? THEN 0 ELSE 1 END ASC,
                    recurrence_count DESC
                LIMIT ?
            """
            rows = conn.execute(sql, params).fetchall()
            return [Experience(**dict(r)) for r in rows]

    def search_golden_patterns(
        self,
        query: str,
        project: str = "global",
        model: str = "all",
        limit: int = 3,
    ) -> list[GoldenPattern]:
        """Search golden patterns using weighted FTS5, project affinity, and model affinity."""
        p = normalize_project(project)
        m = normalize_model(model)
        fts_query = self._sanitize_fts_query(query)
        if not fts_query:
            return []

        with self.get_connection() as conn:
            try:
                # Column weights: context (10.0), title (5.0), explanation (1.0)
                rows = conn.execute(
                    """
                    SELECT gp.*, bm25(golden_patterns_fts, 10.0, 5.0, 1.0) as rank
                    FROM golden_patterns gp
                    JOIN golden_patterns_fts fts ON gp.id = fts.rowid
                    WHERE golden_patterns_fts MATCH ?
                      AND (gp.project = ? OR gp.project = 'global')
                      AND (? = 'all' OR gp.model = 'all' OR gp.model = ?)
                    ORDER BY 
                        CASE 
                            WHEN ? != 'all' AND gp.model = ? THEN 0 
                            WHEN gp.model = 'all' THEN 1 
                            ELSE 2 
                        END ASC,
                        CASE WHEN gp.project = ? THEN 0 ELSE 1 END ASC,
                        rank ASC
                    LIMIT ?
                    """,
                    (fts_query, p, m, m, m, m, p, limit * 2),
                ).fetchall()
                if rows:
                    best_rank = rows[0]["rank"]
                    threshold = min(-0.4, best_rank * 0.3) if best_rank < -1.0 else best_rank * 0.6
                    filtered = [GoldenPattern(**dict(r)) for r in rows if r["rank"] <= threshold][:limit]
                    if filtered:
                        return filtered
                    return [GoldenPattern(**dict(rows[0]))]
            except sqlite3.OperationalError:
                pass

            # Fallback
            tokens = [t.lower() for t in re.findall(r"\w+", query) if len(t) > 2 and t.lower() not in STOPWORDS]
            if not tokens:
                tokens = [t.lower() for t in re.findall(r"\w+", query) if len(t) > 2]
            if not tokens:
                return []
            clauses = ["(context LIKE ? OR title LIKE ? OR explanation LIKE ?)" for _ in tokens]
            params = []
            for t in tokens:
                params.extend([f"%{t}%", f"%{t}%", f"%{t}%"])
            params.extend([p, m, m, m, m, p, limit])

            sql = f"""
                SELECT * FROM golden_patterns
                WHERE ({" OR ".join(clauses)})
                  AND (project = ? OR project = 'global')
                  AND (? = 'all' OR model = 'all' OR model = ?)
                ORDER BY 
                    CASE 
                        WHEN ? != 'all' AND model = ? THEN 0 
                        WHEN model = 'all' THEN 1 
                        ELSE 2 
                    END ASC,
                    CASE WHEN project = ? THEN 0 ELSE 1 END ASC
                LIMIT ?
            """
            rows = conn.execute(sql, params).fetchall()
            return [GoldenPattern(**dict(r)) for r in rows]

    # ==========================
    # Main Consultation Logic
    # ==========================

    def consult(
        self,
        context_query: str = "",
        project: str = "global",
        model: str = "all",
    ) -> ConsultationResult:
        """
        Synthesize rules, mandatory specs, anti-patterns, and golden patterns
        for a task context into an actionable, authoritative guardrail prompt.
        If context_query is empty, 'all', or wildcard, returns all knowledge for the project.
        """
        p = normalize_project(project)
        m = normalize_model(model)
        rules = self.list_rules(p, model=m)
        all_specs = self.list_specs(p)

        ctx_clean = context_query.strip().lower() if context_query else ""
        is_dump_all = ctx_clean in ("", "*", "all", "tudo", "regras", "rules")

        if is_dump_all:
            matched_specs = all_specs
            experiences = self.list_experiences(p, model=m)
            patterns = self.list_golden_patterns(p, model=m)
        else:
            # Match specs against context keywords
            matched_specs = []
            for spec in all_specs:
                triggers = [t.strip().lower() for t in spec.trigger_pattern.split(",") if t.strip()]
                for trig in triggers:
                    if trig in ctx_clean:
                        matched_specs.append(spec)
                        break

            experiences = self.search_experiences(context_query, project=p, model=m, limit=4)
            patterns = self.search_golden_patterns(context_query, project=p, model=m, limit=2)

        # Build prompt
        formatted_prompt = self._format_prompt(
            p,
            context_query or "all",
            rules,
            matched_specs,
            experiences,
            patterns,
            model=m,
        )

        return ConsultationResult(
            project=p,
            context_query=context_query or "all",
            model=m,
            rules=rules,
            mandatory_specs=matched_specs,
            golden_patterns=patterns,
            experiences=experiences,
            formatted_prompt=formatted_prompt,
        )

    def _format_prompt(
        self,
        project: str,
        context: str,
        rules: list[Rule],
        specs: list[MandatorySpec],
        experiences: list[Experience],
        patterns: list[GoldenPattern],
        model: str = "all",
    ) -> str:
        """Format knowledge into an unmistakable markdown system section."""
        model_str = f" | **Model:** `{model}`" if model and model != "all" else ""
        lines = [
            "### 🧠 MEGABRAIN ACTIVE GUARDRAILS & MEMORY",
            f"**Project:** `{project}`{model_str} | **Context:** `{context}`\n",
        ]

        # 1. Rules
        if rules:
            lines.append("#### 🚨 MANDATORY RULES (STRICT COMPLIANCE REQUIRED):")
            for r in rules:
                model_tag = f" [{r.model}]" if r.model and r.model != "all" else ""
                lines.append(f"- **[{r.severity}] ({r.category}){model_tag}**: {r.rule}")
            lines.append("")

        # 2. Mandatory specs
        if specs:
            lines.append("#### 🛑 PREREQUISITE SPECIFICATIONS (READ BEFORE CODING):")
            for s in specs:
                lines.append(f"- 📄 File: `{s.spec_path}`")
                lines.append(f"  👉 Directive: **{s.instruction}** (You MUST inspect this file before generating code/designs).")
            lines.append("")

        # 3. Known Traps & Vaccines (Blind spots)
        if experiences:
            lines.append("#### ⚠️ KNOWN AI BLIND SPOTS (DO NOT REPEAT PREVIOUS MISTAKES):")
            for idx, exp in enumerate(experiences, 1):
                rec_badge = f" [Encountered {exp.recurrence_count}x]" if exp.recurrence_count > 1 else ""
                model_badge = f" [{exp.model}]" if exp.model and exp.model != "all" else ""
                lines.append(f"{idx}. **Context:** `{exp.context}`{model_badge}{rec_badge}")
                lines.append(f"   ❌ **Trap / What Failed:** {exp.what_failed}")
                lines.append(f"   ✅ **Vaccine / Proven Fix:** {exp.fix_applied}")
            lines.append("")

        # 4. Golden Patterns
        if patterns:
            lines.append("#### ⭐ GOLDEN PATTERNS (VERIFIED WORKING IMPLEMENTATION - USE THIS):")
            for pat in patterns:
                model_badge = f" [{pat.model}]" if pat.model and pat.model != "all" else ""
                lines.append(f"##### {pat.title} (`{pat.context}`){model_badge}")
                if pat.explanation:
                    lines.append(f"*{pat.explanation}*")
                lines.append("```")
                lines.append(pat.code_snippet)
                lines.append("```\n")

        if not (rules or specs or experiences or patterns):
            lines.append("*(No specific anti-patterns or mandatory specs recorded for this context yet. Proceed following general best practices.)*\n")

        lines.append(
            "🔒 **AUTONOMOUS SELF-IMPROVEMENT MANDATE**:\n"
            "If during this task you encounter ANY terminal error, syntax failure, TypeError, exception, or unexpected quirk and resolve it:\n"
            "You MUST call `brain_record_experience(context='...', what_failed='...', fix_applied='...', project='...')` "
            "BEFORE delivering your final response to the user. Do NOT wait to be asked. Persist the vaccine immediately!\n"
        )

        return "\n".join(lines)

        if not (rules or specs or experiences or patterns):
            lines.append("*(No specific anti-patterns or mandatory specs recorded for this context yet. Proceed following general best practices.)*\n")

        lines.append(
            "🔒 **AUTONOMOUS SELF-IMPROVEMENT MANDATE**:\n"
            "If during this task you encounter ANY terminal error, syntax failure, TypeError, exception, or unexpected quirk and resolve it:\n"
            "You MUST call `brain_record_experience(context='...', what_failed='...', fix_applied='...', project='...')` "
            "BEFORE delivering your final response to the user. Do NOT wait to be asked. Persist the vaccine immediately!\n"
        )

        return "\n".join(lines)

    def get_stats(self) -> dict:
        """Return counts of memory items."""
        with self.get_connection() as conn:
            r_count = conn.execute("SELECT count(*) as c FROM rules").fetchone()["c"]
            s_count = conn.execute("SELECT count(*) as c FROM mandatory_specs").fetchone()["c"]
            e_count = conn.execute("SELECT count(*) as c FROM experiences").fetchone()["c"]
            p_count = conn.execute("SELECT count(*) as c FROM golden_patterns").fetchone()["c"]
            return {
                "rules": r_count,
                "mandatory_specs": s_count,
                "experiences": e_count,
                "golden_patterns": p_count,
                "db_path": str(self.db_path),
            }
