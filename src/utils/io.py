"""File I/O utility functions for reading and writing text files with proper encoding."""

import pathlib
from typing import Optional, Union


def read_text_file(file_path: Union[str, pathlib.Path], encoding: str = "utf-8") -> str:
    """
    Read a text file with specified encoding.
    
    Args:
        file_path: Path to the file to read
        encoding: Text encoding (default: utf-8)
        
    Returns:
        File contents as string
        
    Raises:
        FileNotFoundError: If file doesn't exist
        UnicodeDecodeError: If encoding fails
    """
    path = pathlib.Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    return path.read_text(encoding=encoding)


def write_text_file(
    file_path: Union[str, pathlib.Path], 
    content: str, 
    encoding: str = "utf-8",
    create_dirs: bool = True
) -> None:
    """
    Write content to a text file with specified encoding.
    
    Args:
        file_path: Path to the file to write
        content: Content to write
        encoding: Text encoding (default: utf-8)
        create_dirs: Create parent directories if they don't exist
        
    Raises:
        OSError: If file cannot be written
    """
    path = pathlib.Path(file_path)
    if create_dirs:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding=encoding)


def ensure_directory(dir_path: Union[str, pathlib.Path]) -> pathlib.Path:
    """
    Ensure a directory exists, creating it if necessary.
    
    Args:
        dir_path: Path to directory
        
    Returns:
        Path object for the directory
    """
    path = pathlib.Path(dir_path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_text_files(
    directory: Union[str, pathlib.Path], 
    pattern: str = "*.txt",
    recursive: bool = False
) -> list[pathlib.Path]:
    """
    List all text files matching a pattern in a directory.
    
    Args:
        directory: Directory to search
        pattern: File pattern to match (default: *.txt)
        recursive: Search recursively in subdirectories
        
    Returns:
        List of matching file paths
    """
    path = pathlib.Path(directory)
    if not path.exists():
        return []
    
    if recursive:
        return list(path.rglob(pattern))
    else:
        return list(path.glob(pattern))

