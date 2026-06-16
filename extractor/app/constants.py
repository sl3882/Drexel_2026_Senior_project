from extractor.lib.input_records import (
    SUPPORTED_INPUT_FILE_SUFFIXES,
    SUPPORTED_LOCAL_HTML_SUFFIXES,
)


SUPPORTED_FILE_SUFFIXES = SUPPORTED_LOCAL_HTML_SUFFIXES | SUPPORTED_INPUT_FILE_SUFFIXES
DATA_OUTPUT_TYPES = ("csv", "xlsx", "txt", "review_report", "highlighted_html")
DEFAULT_MAX_FILE_LIMIT = 500
DEFAULT_FILES_PER_RUN = 5
DEFAULT_MAX_FILES_PER_RUN = 50
DEFAULT_AUTO_RUN_QUEUED_ITEMS = False
BROWSE_PAGE_SIZE = 20
MAX_COMPLETED_JOBS = 20
UI_REFRESH_INTERVAL_MS = 150
APP_BG = "#f6f8fb"
SURFACE = "#ffffff"
BORDER = "#d9e2ec"
TEXT = "#17202a"
MUTED = "#64748b"
PRIMARY = "#1f5eff"
PRIMARY_DARK = "#174bd1"
SUCCESS = "#12805c"
WARN = "#b7791f"
ERROR = "#b42318"
OUTPUT_LABELS = {
    "csv": "CSV results",
    "xlsx": "XLSX workbook",
    "txt": "TXT summary",
    "review_report": "Review report",
    "highlighted_html": "Highlighted HTML",
    "visual_report": "Visual report",
}
