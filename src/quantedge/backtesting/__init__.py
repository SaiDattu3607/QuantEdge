"""Event-driven daily-bar backtesting engine."""

from quantedge.backtesting.data import HistoricalDataHandler
from quantedge.backtesting.engine import BacktestEngine, BacktestExecutionError
from quantedge.backtesting.events import (
    EventEngine,
    FillEvent,
    MarketDataEvent,
    OrderEvent,
    PortfolioEvent,
    SignalEvent,
)
from quantedge.backtesting.execution import ExecutionSimulator
from quantedge.backtesting.models import (
    BacktestConfig,
    BacktestResult,
    MarketBar,
    OrderStatus,
    OrderType,
    Side,
    StrategySpec,
)
from quantedge.backtesting.orders import OrderManager
from quantedge.backtesting.performance import PerformanceAnalyzer
from quantedge.backtesting.portfolio import PortfolioManager, PositionManager
from quantedge.backtesting.runner import StrategyRunner
from quantedge.backtesting.strategies import (
    CointegrationAnalysis,
    MeanReversionStrategy,
    MomentumStrategy,
    PairsTradingStrategy,
    SMACrossoverStrategy,
    builtin_strategy,
    cointegration_pair_analysis,
)
from quantedge.backtesting.strategy import OrderIntent, Strategy, StrategyContext

__all__ = [
    "BacktestConfig",
    "BacktestEngine",
    "BacktestExecutionError",
    "BacktestResult",
    "CointegrationAnalysis",
    "EventEngine",
    "ExecutionSimulator",
    "FillEvent",
    "HistoricalDataHandler",
    "MarketBar",
    "MarketDataEvent",
    "MeanReversionStrategy",
    "MomentumStrategy",
    "OrderEvent",
    "OrderIntent",
    "OrderManager",
    "OrderStatus",
    "OrderType",
    "PairsTradingStrategy",
    "PerformanceAnalyzer",
    "PortfolioEvent",
    "PortfolioManager",
    "PositionManager",
    "SMACrossoverStrategy",
    "Side",
    "SignalEvent",
    "Strategy",
    "StrategyContext",
    "StrategyRunner",
    "StrategySpec",
    "builtin_strategy",
    "cointegration_pair_analysis",
]
