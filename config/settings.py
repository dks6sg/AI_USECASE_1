"""
Configuration Settings for Pipeline Debug Agent

Centralized configuration management with environment variable support.
Integrates Azure DevOps, Fabric, and LLM provider settings.
"""

import os
from dataclasses import dataclass, field
from typing import List


@dataclass
class AzureOpenAIConfig:
    """Azure OpenAI configuration"""
    endpoint: str = field(default_factory=lambda: os.getenv("AZURE_OPENAI_ENDPOINT", ""))
    api_key: str = field(default_factory=lambda: os.getenv("AZURE_OPENAI_KEY", ""))
    deployment_name: str = field(default_factory=lambda: os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4"))
    api_version: str = "2024-02-01"
    temperature: float = 0.0
    max_tokens: int = 4096


@dataclass
class AnthropicConfig:
    """Anthropic Claude configuration"""
    api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    model: str = field(default_factory=lambda: os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"))
    temperature: float = 0.0
    max_tokens: int = 4096


@dataclass
class AzureDevOpsConfig:
    """Azure DevOps configuration for repo and work item access"""
    organization: str = field(default_factory=lambda: os.getenv("AZDO_ORGANIZATION", ""))
    project: str = field(default_factory=lambda: os.getenv("AZDO_PROJECT", ""))
    repository: str = field(default_factory=lambda: os.getenv("AZDO_REPOSITORY", "fabric-adf-gen2-project"))
    pat: str = field(default_factory=lambda: os.getenv("AZDO_PAT", ""))
    api_version: str = "7.0"

    @property
    def base_url(self) -> str:
        return f"https://dev.azure.com/{self.organization}/{self.project}"

    @property
    def api_url(self) -> str:
        return f"https://dev.azure.com/{self.organization}/{self.project}/_apis"


@dataclass
class FabricConfig:
    """Microsoft Fabric configuration for warehouse/lakehouse access"""
    workspace_id: str = field(default_factory=lambda: os.getenv("FABRIC_WORKSPACE_ID", ""))
    warehouse_server: str = field(default_factory=lambda: os.getenv("FABRIC_WAREHOUSE_SERVER", ""))
    warehouse_database: str = field(default_factory=lambda: os.getenv("FABRIC_WAREHOUSE_DATABASE", "gold_datawarehouse"))
    connection_string: str = field(default_factory=lambda: os.getenv("FABRIC_CONNECTION_STRING", ""))
    use_azure_ad: bool = True


@dataclass
class CodebaseConfig:
    """Codebase path mappings for the Fabric repo"""
    dataflows_path: str = "definitions/dataflows"
    pipelines_path: str = "definitions/pipelines"
    notebooks_path: str = "notebooks"
    schemas_path: str = "schemas"

    silver_tables: List[str] = field(default_factory=lambda: [
        "silver_transactions", "silver_transaction_totals", "silver_stores",
        "silver_customers", "silver_customer_contacts", "silver_customer_addresses",
        "silver_line_items", "silver_products", "silver_line_item_discounts",
        "silver_payments", "silver_fulfillment", "silver_audit_trail",
        "silver_quarantine", "silver_etl_watermark"
    ])

    gold_tables: List[str] = field(default_factory=lambda: [
        "DimCustomer", "DimProduct", "DimStore", "DimDate",
        "DimPaymentMethod", "DimChannel",
        "FactSalesLine", "FactPayment", "FactShipment", "FactRiskEvent"
    ])


@dataclass
class CostConfig:
    """Cost tracking and limits"""
    input_token_cost: float = 0.03
    output_token_cost: float = 0.06
    daily_token_limit: int = field(default_factory=lambda: int(os.getenv("DAILY_TOKEN_LIMIT", "100000")))
    daily_cost_limit: float = field(default_factory=lambda: float(os.getenv("DAILY_COST_LIMIT", "10.0")))
    cost_alert_threshold: float = 5.0


@dataclass
class Settings:
    """Main settings container"""
    azure_openai: AzureOpenAIConfig = field(default_factory=AzureOpenAIConfig)
    anthropic: AnthropicConfig = field(default_factory=AnthropicConfig)
    azdo: AzureDevOpsConfig = field(default_factory=AzureDevOpsConfig)
    fabric: FabricConfig = field(default_factory=FabricConfig)
    codebase: CodebaseConfig = field(default_factory=CodebaseConfig)
    cost: CostConfig = field(default_factory=CostConfig)

    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "anthropic"))
    mock_mode: bool = field(default_factory=lambda: os.getenv("DEBUG_MOCK_MODE", "true").lower() == "true")
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))


def load_settings() -> Settings:
    """Load settings from environment"""
    return Settings()


settings = load_settings()


class CostTracker:
    """Track API costs to prevent runaway spending."""

    def __init__(self, config: CostConfig):
        self.config = config
        self._daily_input_tokens = 0
        self._daily_output_tokens = 0
        self._last_reset_date = None

    def _check_reset(self):
        from datetime import date
        today = date.today()
        if self._last_reset_date != today:
            self._daily_input_tokens = 0
            self._daily_output_tokens = 0
            self._last_reset_date = today

    def record_usage(self, input_tokens: int, output_tokens: int):
        self._check_reset()
        self._daily_input_tokens += input_tokens
        self._daily_output_tokens += output_tokens

    @property
    def daily_cost(self) -> float:
        self._check_reset()
        input_cost = (self._daily_input_tokens / 1000) * self.config.input_token_cost
        output_cost = (self._daily_output_tokens / 1000) * self.config.output_token_cost
        return input_cost + output_cost

    @property
    def daily_tokens(self) -> int:
        self._check_reset()
        return self._daily_input_tokens + self._daily_output_tokens

    def is_over_limit(self) -> bool:
        if self.config.daily_token_limit > 0 and self.daily_tokens >= self.config.daily_token_limit:
            return True
        if self.config.daily_cost_limit > 0 and self.daily_cost >= self.config.daily_cost_limit:
            return True
        return False

    def get_status(self) -> dict:
        return {
            "daily_input_tokens": self._daily_input_tokens,
            "daily_output_tokens": self._daily_output_tokens,
            "daily_total_tokens": self.daily_tokens,
            "daily_cost_usd": round(self.daily_cost, 4),
            "token_limit": self.config.daily_token_limit,
            "cost_limit_usd": self.config.daily_cost_limit,
            "is_over_limit": self.is_over_limit(),
        }


cost_tracker = CostTracker(settings.cost)
