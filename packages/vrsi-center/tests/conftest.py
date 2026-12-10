import os
import sys

if not os.environ.get("VRSI_TEST_INSTALLED"):  # else the installed vrsi and vrsi-center are tested
    here = os.path.dirname(__file__)
    for src in (os.path.join(here, "..", "src"), os.path.join(here, "..", "..", "..", "src")):
        sys.path.insert(0, src)

os.environ["VRSI_LANG"] = "en"  # tests read English output whatever the machine's locale is
