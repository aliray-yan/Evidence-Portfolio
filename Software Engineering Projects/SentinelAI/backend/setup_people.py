"""Select the verified YOLO person model that draws boxes on flagged moments."""

import argparse
from .config import ROOT
from .setup_exchange import read_selection, verified_person_model, write_selection


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Allow downloading the verified public person model if missing")
    args = parser.parse_args()
    target, source = verified_person_model(args.download, "backend.setup_people")
    state = read_selection()
    state["models"]["person_model"] = {
        "path": target.relative_to(ROOT).as_posix(),
        "files": {target.name: source["sha256"]},
        "source": source["url"],
        "license": source["license"],
        "scope": "Person boxes shown to reviewers on already flagged moments. Never raises, removes or scores a finding.",
    }
    write_selection(state)
    print("Selected the verified person model for boxes on flagged moments. Restart the backend to use it.")


if __name__ == "__main__":
    main()
