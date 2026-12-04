"""
Team-managing task — practice entry point (separate from main.py; never starts the experiment).

    python practice_main.py --block 0      practice block 0 only (competence visible), then exits
    python practice_main.py --block 1      practice block 1 only (synergy visible), then exits
    python practice_main.py --block all    both blocks
    add --subject 001 to skip the subject dialog

Output only under practice/data/. Details: practice/main.py.
"""

from practice.main import main

if __name__ == "__main__":
    main()
