import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from .db import Base


def _uuid() -> str:
    return uuid.uuid4().hex


class Project(Base):
    __tablename__ = "projects"

    id = Column(String, primary_key=True, default=_uuid)
    name = Column(String, nullable=False)
    video_filename = Column(String, nullable=False)
    output_filename = Column(String, nullable=True)

    source_lang = Column(String, default="")
    target_lang = Column(String, default="ko")

    # created -> processing -> review -> generating -> done / error
    status = Column(String, default="created")
    stage = Column(String, default="")
    progress = Column(Integer, default=0)
    error = Column(Text, default="")
    duration = Column(Float, default=0.0)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    segments = relationship(
        "Segment",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="Segment.order_index",
    )


class Segment(Base):
    __tablename__ = "segments"

    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False)

    # voiceover | subtitle | ui
    type = Column(String, default="voiceover")
    source_text = Column(Text, default="")
    target_text = Column(Text, default="")

    start = Column(Float, default=0.0)
    end = Column(Float, default=0.0)

    bbox_json = Column(Text, nullable=True)   # [x, y, w, h] 归一化
    style_json = Column(Text, nullable=True)  # {font_size, color, align}

    order_index = Column(Integer, default=0)
    status = Column(String, default="auto")   # auto | reviewed
    skip = Column(Boolean, default=False)
    tts_path = Column(String, nullable=True)

    project = relationship("Project", back_populates="segments")
