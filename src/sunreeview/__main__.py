"""``python -m sunreeview`` runs the command line."""

from sunreeview.cli import main
from sunreeview.trust import use_system_trust

if __name__ == "__main__":
    use_system_trust()
    raise SystemExit(main())
