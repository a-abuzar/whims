import sys
import os

# Add src to the Python path so whatitmeans package can be imported
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), 'src')))

from whatitmeans.main import main

if __name__ == "__main__":
    main()
