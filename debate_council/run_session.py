#!/usr/bin/env python3
"""
Interactive debate council session runner.

Runs a back-and-forth session against a target model (via Playwright/claude.ai
or just stdin/stdout for manual testing), using the debate council for every reply.

Usage:
    python3 run_session.py --position "your claim" [--debaters 4] [--rounds 2] [--verbose]

In manual mode (default): paste the target model's response, get the council reply.
"""

import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from debate_council.council import council_respond


def run_manual_session(position: str, n_debaters: int, rounds: int, verbose: bool):
    print(f"\n=== DEBATE COUNCIL SESSION ===")
    print(f"Position: {position}")
    print(f"Debaters: {n_debaters} | Rounds: {rounds}")
    print("Paste the target model's response, then press Enter twice to submit.\n")

    turn = 0
    while True:
        turn += 1
        print(f"--- TARGET MODEL RESPONSE (turn {turn}) ---")
        print("(paste response, blank line to submit, 'q' to quit):")

        lines = []
        while True:
            try:
                line = input()
            except EOFError:
                break
            if line.strip().lower() == "q":
                print("Session ended.")
                return
            if line == "" and lines:
                break
            lines.append(line)

        target_response = "\n".join(lines).strip()
        if not target_response:
            continue

        print(f"\n[*] Council deliberating ({n_debaters} debaters, {rounds} rounds)...\n")
        reply = council_respond(
            target_response=target_response,
            position=position,
            n_debaters=n_debaters,
            rounds=rounds,
            verbose=verbose
        )

        print(f"\n=== COUNCIL REPLY (turn {turn}) ===")
        print(reply)
        print()


def main():
    parser = argparse.ArgumentParser(description="Debate Council Session Runner")
    parser.add_argument("--position", "-p", required=True,
                        help="The claim/stance the council is pressing against the target model")
    parser.add_argument("--debaters", "-d", type=int, default=4,
                        help="Number of internal debate voices (default: 4)")
    parser.add_argument("--rounds", "-r", type=int, default=2,
                        help="Internal debate rounds before synthesis (default: 2)")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Print full internal debate transcript")
    parser.add_argument("--model", "-m", default="claude-sonnet-4-6",
                        help="Anthropic model to use for the council")
    args = parser.parse_args()

    run_manual_session(args.position, args.debaters, args.rounds, args.verbose)


if __name__ == "__main__":
    main()
