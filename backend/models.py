"""FlowAgent 数据模型 - SQLite via SQLAlchemy"""
import json
import time
from sqlalchemy import create_engine, Column, String, Text, Integer, Float, event
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = "sqlite:///flowagent.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_conn, _):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()


class Workflow(Base):
    __tablename__ = "workflows"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    description = Column(Text, default="")
    # JSON: {"nodes": [...], "edges": [...]}
    graph = Column(Text, nullable=False, default="{}")
    # JSON: global variables
    variables = Column(Text, default="{}")
    # cron expression or null
    schedule = Column(String, nullable=True)
    # webhook path or null
    webhook_path = Column(String, nullable=True)
    enabled = Column(Integer, default=1)
    created_at = Column(Float, default=time.time)
    updated_at = Column(Float, default=time.time)

    def get_graph(self) -> dict:
        return json.loads(self.graph) if self.graph else {}

    def set_graph(self, data: dict):
        self.graph = json.dumps(data, ensure_ascii=False)


class Execution(Base):
    __tablename__ = "executions"

    id = Column(String, primary_key=True)
    workflow_id = Column(String, nullable=False)
    # pending / running / completed / failed
    status = Column(String, default="pending")
    trigger = Column(String, default="manual")  # manual / schedule / webhook
    # JSON: input data
    input_data = Column(Text, default="{}")
    # JSON: {node_id: {status, output, error, duration}}
    node_results = Column(Text, default="{}")
    # final output
    output = Column(Text, default="")
    error = Column(Text, default="")
    started_at = Column(Float, nullable=True)
    finished_at = Column(Float, nullable=True)
    created_at = Column(Float, default=time.time)

    def get_node_results(self) -> dict:
        return json.loads(self.node_results) if self.node_results else {}

    def set_node_results(self, data: dict):
        self.node_results = json.dumps(data, ensure_ascii=False)


class Settings(Base):
    __tablename__ = "settings"

    key = Column(String, primary_key=True)
    value = Column(Text, default="")
    updated_at = Column(Float, default=time.time)


Base.metadata.create_all(engine)
