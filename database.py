from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, sessionmaker

import config

Base = declarative_base()


class Transaction(Base):
    __tablename__ = 'transactions'

    id = Column(Integer, primary_key=True)
    txid = Column(String(64), unique=True, nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow)
    confirmed = Column(Boolean, default=False)
    fee_sat = Column(Integer)
    size = Column(Integer)
    weight = Column(Integer)
    total_input_sat = Column(Integer)
    total_output_sat = Column(Integer)
    block_height = Column(Integer, nullable=True)
    source = Column(String(50), default='mempool')
    raw_json = Column(Text, nullable=True)

    inputs = relationship("TransactionInput", back_populates="transaction", cascade="all, delete-orphan")
    outputs = relationship("TransactionOutput", back_populates="transaction", cascade="all, delete-orphan")


class TransactionInput(Base):
    __tablename__ = 'transaction_inputs'

    id = Column(Integer, primary_key=True)
    transaction_id = Column(Integer, ForeignKey('transactions.id'))
    address = Column(String(100))
    value_sat = Column(Integer)

    transaction = relationship("Transaction", back_populates="inputs")


class TransactionOutput(Base):
    __tablename__ = 'transaction_outputs'

    id = Column(Integer, primary_key=True)
    transaction_id = Column(Integer, ForeignKey('transactions.id'))
    address = Column(String(100))
    value_sat = Column(Integer)

    transaction = relationship("Transaction", back_populates="outputs")


class TargetAddress(Base):
    __tablename__ = 'target_addresses'

    id = Column(Integer, primary_key=True)
    address = Column(String(128), unique=True, nullable=False, index=True)
    label = Column(String(120), nullable=True)
    asset = Column(String(32), default='BTC', nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_checked_at = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)


class AlertRule(Base):
    __tablename__ = 'alert_rules'

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    metric = Column(String(50), nullable=False)
    operator = Column(String(8), default='>=', nullable=False)
    threshold = Column(Float, nullable=False)
    window_minutes = Column(Integer, default=60, nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Alert(Base):
    __tablename__ = 'alerts'

    id = Column(Integer, primary_key=True)
    type = Column(String(50))
    message = Column(Text)
    txid = Column(String(64))
    timestamp = Column(DateTime, default=datetime.utcnow)
    triggered = Column(Boolean, default=False)
    severity = Column(String(20), default='medium')
    rule_id = Column(Integer, ForeignKey('alert_rules.id'), nullable=True)

    rule = relationship("AlertRule")


class AddressTransaction(Base):
    __tablename__ = 'address_transactions'
    __table_args__ = (
        UniqueConstraint('address', 'txid', 'direction', name='uq_address_tx_direction'),
    )

    id = Column(Integer, primary_key=True)
    address = Column(String(128), nullable=False, index=True)
    txid = Column(String(64), nullable=False, index=True)
    direction = Column(String(12), nullable=False)
    value_sat = Column(Integer, default=0, nullable=False)
    confirmed = Column(Boolean, default=False, nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)
    asset = Column(String(32), default='BTC', nullable=False)


class ListeningState(Base):
    __tablename__ = 'listening_state'

    id = Column(Integer, primary_key=True)
    asset = Column(String(32), unique=True, default='BTC', nullable=False)
    enabled = Column(Boolean, default=False, nullable=False)
    interval_seconds = Column(Integer, default=30, nullable=False)
    limit_per_cycle = Column(Integer, default=25, nullable=False)
    last_cycle_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)


config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(f'sqlite:///{config.DATABASE_PATH}')
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)


def get_session():
    return Session()
