"""Ask from the command line: python -m ormuri "What is the word for water?""""
import sys

from .pipeline import Tutor

sys.stdout.reconfigure(encoding="utf-8")
if len(sys.argv) < 2:
    sys.exit(__doc__)
r = Tutor().answer(sys.argv[1])
print(r["answer"], "\n")
for h in r.get("items", []):
    print(f"{h['word']}  [{h['ipa']}]  {h['label']}")
for h in r["headwords"]:
    print(f"{h['word']}  [{h['ipa']}]  {h['short']}")
for x in r["lines"]:
    print(f"\n{x['ormuri']}\n{x['roman']}\n{x['translation']}   ({x['status']})")
for n in r["notes"]:
    print("-", n)
