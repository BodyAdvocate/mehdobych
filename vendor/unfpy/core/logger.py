"""Logging for unifloc calculations."""

import logging


def get_logger(name: str) -> logging.Logger:
    """
    Get a named logger for unfpy module.

    :param name: logger name suffix. Type: str
    :return: configured logger. Type: logging.Logger
    """
    logger = logging.getLogger(f'unfpy.{name}')
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter('%(name)s: %(message)s'))
        logger.addHandler(handler)
    return logger


class CalcLogger:
    """Simple message collector (mirrors VBA CLogger)."""

    def __init__(self) -> None:
        self._messages = []

    def add_msg(self, msg: str) -> None:
        """
        Add message to log.

        :param msg: message text. Type: str
        """
        self._messages.append(str(msg))

    def get_str(self) -> str:
        """
        Get all messages as single string.

        :return: joined messages. Type: str
        """
        return '\n'.join(self._messages)

    def clear(self) -> None:
        """Clear all messages."""
        self._messages.clear()
