"""Fetch public profile data, then pixelate the public avatar. No secrets persist."""
import json, os, urllib.request, io, datetime
from pathlib import Path
from PIL import Image, ImageOps

cfg = json.loads(Path("profile/config.json").read_text())
token = os.environ.get("GITHUB_TOKEN")
if not token:
    raise SystemExit("No GITHUB_TOKEN; existing data retained.")
query = """query($login: String!, $from: DateTime!, $to: DateTime!, $cursor: String) {
  user(login:$login) {
    avatarUrl
    contributionsCollection(from:$from,to:$to) {
      totalCommitContributions totalPullRequestContributions totalIssueContributions
      contributionCalendar { weeks { contributionDays { date weekday contributionCount contributionLevel } } }
    }
    repositories(first:100, after:$cursor, ownerAffiliations:OWNER, privacy:PUBLIC, isFork:false) {
      totalCount pageInfo { hasNextPage endCursor }
      nodes { stargazerCount languages(first:20,orderBy:{field:SIZE,direction:DESC}) { edges { size node { name } } } }
    }
  }
}"""
now = datetime.datetime.now(datetime.timezone.utc)
start = now - datetime.timedelta(days=364)
variables = {"login":cfg["username"],"from":start.isoformat(),"to":now.isoformat(),"cursor":None}
def request():
    req = urllib.request.Request("https://api.github.com/graphql",
        data=json.dumps({"query":query,"variables":variables}).encode(),
        headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","User-Agent":"profile-cards"})
    with urllib.request.urlopen(req,timeout=30) as r:
        answer=json.load(r)
    if answer.get("errors"):
        raise RuntimeError(str(answer["errors"]))
    return answer["data"]["user"]

u=request()
collection=u["contributionsCollection"]
repos=u["repositories"]
stars=0
languages={}
while True:
    for repo in repos["nodes"]:
        stars+=repo["stargazerCount"]
        for item in repo["languages"]["edges"]:
            name=item["node"]["name"]
            languages[name]=languages.get(name,0)+item["size"]
    if not repos["pageInfo"]["hasNextPage"]:
        break
    variables["cursor"]=repos["pageInfo"]["endCursor"]
    repos=request()["repositories"]
levels={"NONE":0,"FIRST_QUARTILE":1,"SECOND_QUARTILE":2,"THIRD_QUARTILE":3,"FOURTH_QUARTILE":4}
weeks=[]
for week in collection["contributionCalendar"]["weeks"]:
    days=[None]*7
    for d in week["contributionDays"]:
        days[d["weekday"]]={"date":d["date"],"count":d["contributionCount"],"level":levels[d["contributionLevel"]]}
    weeks.append(days)
data={"stats":{"commits":collection["totalCommitContributions"],"prs":collection["totalPullRequestContributions"],"issues":collection["totalIssueContributions"],"stars":stars,"repos":u["repositories"]["totalCount"]},"languages":[{"name":k,"bytes":v} for k,v in sorted(languages.items())],"weeks":weeks}
# Only the public avatar URL is requested, never forward the GitHub token.
try:
    req=urllib.request.Request(u["avatarUrl"],headers={"User-Agent":"profile-cards"})
    with urllib.request.urlopen(req,timeout=30) as r:
        im=Image.open(io.BytesIO(r.read())).convert("RGB")
    im=ImageOps.fit(im,(40,40),method=Image.Resampling.LANCZOS)
    gray=ImageOps.autocontrast(im.convert("L"),cutoff=1)
    data["avatar"]=[min(4, v*5//256) for v in gray.getdata()]
except Exception as e:
    print("Avatar unavailable; initials retained:",type(e).__name__)
Path("profile/data.json").write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"))+"\n")
