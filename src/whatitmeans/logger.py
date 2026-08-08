import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from .config import get_log_dir

def setup_logger() -> logging.Logger:
    """
    Sets up a sanitized rotating file logger.
    Logs are strictly limited to diagnostics, no user data (clipboard, definitions) is logged.
    """
    logger = logging.getLogger("whatitmeans")
    logger.setLevel(logging.INFO)
    
    # Avoid adding handlers multiple times if setup is called again
    if not logger.handlers:
        log_file = get_log_dir() / "whatitmeans.log"
        
        # 5 MB max per file, 3 backups
        handler = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
        formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(module)s - %(message)s")
        handler.setFormatter(formatter)
        
        logger.addHandler(handler)
        
    return logger

log = setup_logger()
