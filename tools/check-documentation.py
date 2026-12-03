"""Check Gradle DSL documentation against the committed source contract."""
import re
from pathlib import Path
root = Path(__file__).resolve().parents[1]
source = (root / "src/main/groovy/io/github/pitinga/grype/GrypeExtension.groovy").read_text()
doc = (root / "README.md").read_text(encoding="utf-8")
native = re.findall(r"void set\w+\(Object value\) \{ option\('(\w+)', value\) \}", source)
getters = re.findall(r"Object get(\w+)\(\) \{ nativeValues\['([\w-]+)'\] \}", source)
expected = {(n[0].lower()+n[1:], flag) for n, flag in getters}
rows = re.findall(r"^\| \x60(\w+)\x60 \| \x60--([\w-]+)\x60[^|]*\| unset \|$", doc, re.M)
assert len(rows) == len(native) and set(rows) == expected and {n for n, _ in rows} == set(native), "Native property documentation drift"
properties = dict(re.findall(r"^\s+(?:String|boolean|List<String>|Map<String,String>)\s+(\w+)\s*=\s*(.+)$", source, re.M))
defaults = dict(re.findall(r"^\| (\w+) \| [^|]+ \| \x60([^\x60]+)\x60 \|", doc, re.M))
assert defaults == {k: v.strip("'") if v != "''" else "''" for k,v in properties.items()}, "Plugin defaults drift"
print("Gradle DSL documentation check passed")
