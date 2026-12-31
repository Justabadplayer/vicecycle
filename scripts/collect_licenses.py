"""Copy unmodified installed dependency license notices into a distribution."""
import importlib.metadata as md
import re
import shutil
import sys
from pathlib import Path

def main():
    dest=Path(sys.argv[1]);dest.mkdir(parents=True,exist_ok=True)
    count=0;index=[]
    for dist in md.distributions():
        name=dist.metadata.get("Name","unknown")
        files=[]
        for f in dist.files or ():
            if not re.search(r"(license|licence|copying|notice)",f.name,re.I):continue
            if not (".dist-info" in str(f) or f.name.lower().startswith(("license","copying","notice"))):continue
            source=Path(dist.locate_file(f))
            if source.is_file() and source.stat().st_size<2_000_000:
                location=dest/re.sub(r"[^a-zA-Z0-9_.-]","_",name)/f.name
                location.parent.mkdir(parents=True,exist_ok=True)
                # Preserve separate files even when their leaf names are identical.
                if location.exists():location=location.with_name(f.name+"-"+str(count))
                shutil.copyfile(source,location);files.append(str(location.relative_to(dest)));count+=1
        index.append(f"{name} {dist.version}: "+(", ".join(files) if files else "No separate license file in wheel metadata; see THIRD_PARTY_NOTICES.txt and upstream project."))
    base=Path(sys.base_prefix)
    for p in (base/"LICENSE.txt",base/"LICENSE",base/"LICENSE.md"):
        if p.is_file():shutil.copyfile(p,dest/("Python-"+p.name));count+=1
    for p in (base/"tcl").rglob("*"):
        if p.is_file() and p.name.lower().startswith(("license","copying")):
            shutil.copyfile(p,dest/(p.parent.name+"-"+p.name));count+=1
    (dest/"INDEX.txt").write_text("\n".join(sorted(index))+"\n",encoding="utf-8")
    print(f"Copied {count} upstream license files")
if __name__=="__main__":main()
