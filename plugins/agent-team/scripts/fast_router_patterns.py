"""The offline router's pattern tables and word lists; `fast_router.py` holds the rules that read them.

Patterns run on lowercased text with diacritics stripped, so Vietnamese typed with
or without them matches the same entry. The aim is to know when the rules do not
know, not to cover every phrasing.
"""

# Not preposition, so "create a button for the app" does not read as a new app.
_WORD = r"(?:(?!(?:for|to|in|on|of|with|from|that)\b)[\w-]+ )"
_NOT_PART_OF_AN_APP = r"(?!\s+(?:icon|logo|name|settings?|screen|page|button|tray|version))"

PROJECT_PATTERNS = (
    r"\bfrom scratch\b",
    r"\bgreenfield\b",
    r"\bre-?architect\w*",
    r"\bre-?writ(?:e|ing)\b[^.,;]{0,30}?\b(?:app|application|system|service|backend|frontend"
    r"|platform|codebase|engine|server|client|website)\b",
    r"\bnew (?:micro-?)?(?:app|application|service|subsystem|system|platform)\b" + _NOT_PART_OF_AN_APP,
    r"\b(?:build|create|design|develop)(?: me)? (?:a|an|our) " + _WORD
    + r"{0,3}?(?:app|application|system|platform|workspace|marketplace)\b" + _NOT_PART_OF_AN_APP,
    r"\b(?:design|build|introduce|move|split|convert|migrat\w+|redesign|rework)\b[^.]{0,80}"
    r"\b(?:architecture|microservices|multi-tenan(?:t|cy)|event-driven)\b",
    r"\bnew (?:architecture|data model|database schema)\b",
    r"\bmigrat\w*\b[^.]{0,40}\b(?:monolith\w*|database|backend|platform|app)\b",
    r"\b(?:multiple|several) epics\b",
    r"\b(?:xay dung|viet|lam|thiet ke|phat trien)\b[^.]{0,80}\btu dau\b",
    r"\bviet lai\b[^.]{0,30}\b(?:he thong|ung dung|app|backend|frontend|toan bo|website)\b",
    r"\b(?:xay dung|xay|tao|thiet ke|phat trien|lam)(?: mot)? (?:he thong|ung dung|nen tang|dich vu moi|app moi)\b",
    r"\b(?:thiet ke|xay dung)(?: lai)? kien truc\b|\btai kien truc\b|\bkien truc (?:moi|lai)\b",
    r"\b(?:di chuyen|chuyen doi)\b[^.]{0,40}\b(?:he thong|co so du lieu|database|kien truc|microservices)\b",
)

# Matched first and cut out of the text, so "add a missing null check" does not
# also count as the feature verb "add".
QUICK_PATTERNS = (
    r"\badd(?:ing)? (?:a |an |the )?(?:missing )?(?:null checks?|code comments?|comments? (?:to|explaining)|type annotations?)\b",
    r"\b(?:typos?|misspell\w*|spelling|null checks?|copyright|code comments?|dead code)\b",
    r"\b(?:hover|button) colou?r\b",
    r"\bunused (?:imports?|variables?)\b",
    r"\bhandle (?:a )?(?:null|undefined)\b",
    r"\bno behaviou?r(?:al)? change\b",
    r"\blint (?:errors?|warnings?)\b",
    r"\b(?:fix(?:es|ed|ing)?|bugs?|bugfix|hotfix|bump(?:ing)?|rename|refactor(?:ing)?|crash(?:es|ing)?)\b",
    r"\b(?:upgrade|update)\b[^.]{0,40}\b(?:dependenc\w+|packages?|library|to v?\d+\.\d+)",
    r"\bsua\b[^.]{0,20}\bloi\b|\bkhac phuc loi\b|\bchinh ta\b",
    r"\bdoi (?:ten|mau)\b",
    r"\b(?:nang cap|cap nhat) (?:thu vien|phien ban|dependency|package)\b",
)

# Imperative position: start of the request or of a clause. Elsewhere these words
# are usually nouns ("fix the build", "the support page").
_CLAUSE = r"(?:^|[.;,]\s*|\band |\bplease )"
_VI_THING = (r"(?:man hinh|nut|tinh nang|chuc nang|trang|api|endpoint|cot|truong|bo loc"
             r"|form|bao cao|dang nhap|thong bao|che do)\b")

# A bare verb is the request's action only at the start of a clause or after a lead-in
# ("can you", "need to"). Elsewhere it is often a noun: "the enable toggle".
_ACTION = r"(?:^|[.;:,\n]\s*(?:[-*] )?|\b(?:and|also|then|please|you|to|should|must) )"

FEATURE_PATTERNS = (
    _ACTION + r"(?:add(?:s|ing)?|implement(?:s|ing)?|introduce|integrate|allow(?:s|ing)?|enable|reject"
    r"|validate|let users)\b",
    _CLAUSE + r"(?:show|display|send|support|export|import|create|build|develop)\b",
    r"\b(?:build|create) (?:a|an|new)\b",
    r"\bthem (?:(?:mot|cac) )?" + _VI_THING,
    r"\b(?:tao|lam|xay dung|phat trien|bo sung)(?: them)?(?: mot)? " + _VI_THING,
    r"\b(?:cho phep|tich hop)\b",
    _CLAUSE + r"hien thi\b",
)

# Stripped of its accents "them" is an English word, so the bare verb only counts accented.
ACCENTED_FEATURE_PATTERN = "\\bth\u00eam\\b"

# A column, index, constraint or table being added, dropped or altered: the word lists
# cannot tell one additive column from a new data model, so no tier is named. The verb
# has to govern the noun ("add a button on the orders table" changes no table).
_SCHEMA_VERB = r"\b(?:add|drop|remove|delete|alter|create|change|modify|rename|need)(?:s|ing)?"
_SCHEMA_MODIFIERS = r"(?: (?!(?:to|from|on|in|for|of|with|and)\b)[\w`'\".-]+){0,4}? "
_SCHEMA_PART = (r"(?:columns?|index(?:es)?|indices|constraints?|foreign keys?|primary keys?)(?![\w-]|\.\w)"
                r"(?!\s+(?:filter\w*|sort\w*|width|height|header|gap|layout|resiz\w*|visibility|chart)\b)")
_SCHEMA_TABLE = (r"table\b(?!\s+(?:of contents|component|view|widget|border|header|footer|style|cell"
                 r"|padding|layout|sorting|filter\w*|row)\b)")
SCHEMA_PATTERNS = (
    _SCHEMA_VERB + _SCHEMA_MODIFIERS + r"(?:" + _SCHEMA_PART + r"|" + _SCHEMA_TABLE + r")",
    r"\b(?:change|alter|modify)\b[^.;,]{0,20}\b(?:type|default|nullability) of\b[^.;,]{0,30}\bcolumns?\b",
    r"\bmake\b[^.;,]{0,30}\bcolumns?\b[^.;,]{0,10}\b(?:unique|nullable|not null|required|optional)\b",
    r"\b(?:them|xoa|bo|doi|sua|tao|thay doi|cap nhat) (?:(?:mot|cac|kieu du lieu|kieu|ten|them|truong) )*"
    r"(?:cot|index|chi muc|rang buoc|khoa ngoai|khoa chinh)\b",
    r"\b(?:them|xoa|sua|tao|doi ten) (?:(?:mot|cac) )?bang\b"
    r"(?! (?:cach|tay|dieu khien|gia|xep hang|tin|mau)\b)",
)

# A feature verb next to one of these may really be a PROJECT (data model or architecture).
DOUBT_PATTERNS = (
    r"\b(?:migrat\w+|schema|data model|architecture|microservices|multi-tenan(?:t|cy)|re-?write|kien truc|viet lai)\b",
) + SCHEMA_PATTERNS

# Words that say a "fix" or "refactor" is not a small one.
SCOPE_PATTERNS = (
    r"\b(?:whole|entire|everything|toan bo)\b",
    r"\ball (?:(?:of )?(?:the|our) )?(?:services|apps|modules)\b",
)

# A second clause with its own verb or want makes a request compound: the tier the
# first clause suggests no longer covers it. A bare conjunction ("and its callers")
# does not. Each language has its own verbs, so English "them" is not "th\u00eam".
_LEAD_IN = r"(?:(?:also|then|please|we|i|you|it|they|should|must|to|can|will) )*"
COMPOUND_PATTERNS = (
    r"(?:\band\b|\balso\b|;|\bso(?: that)? it\b|\bthen\b|\bplus\b) *" + _LEAD_IN
    + r"(?:add|implement|build|create|replace|remove|drop|turn|move|split|convert|support|make"
    r"|change|rewrite|redesign|migrate|introduce|integrate|allow|enable|send|show|display|export"
    r"|import|store|sell|handle|switch|want|need|would like)(?:s|es)?\b",
    r"(?:\bva\b|\bdong thoi\b|\broi\b|;) *(?:(?:cung|toi|chung toi) )*"
    r"(?:them|xoa|sua|thay|chuyen|tach|gop|lam|tao|xay|viet|doi|cho phep|tich hop|bo sung|muon|can"
    r"|nang cap|cap nhat|hien thi|gui|ho tro|thiet ke|bien)\b",
)

# A "rename" or "refactor" whose result is a different shape is not a small one.
RESTRUCTURE_PATTERN = (
    r"\binto (?:a|an|its own|their own|separate|multiple|several|independent|distinct|different|smaller)\b"
    r"|\btach\b[^.]{0,40}\bthanh\b"
)

# "Build a <thing>" is a confident feature only when the thing is a small unit.
# The head noun decides: "page builder" is a builder, not a page.
_BUILD_OBJECT = (
    r"\b(?:build|create|develop|make)(?: me| us)? (?:a|an|our|new) (?:new )?(.+?)"
    r"(?= (?:for|to|in|on|of|with|from|that|which|so|and|showing|using|when|where|by|as)\b|[.,;:]|$)"
)
SMALL_UNITS = frozenset((
    "button endpoint screen page field test column table form dialog modal toggle filter "
    "component function method helper script command flag option setting report notification "
    "email webhook job hook route api dropdown checkbox tooltip banner menu tab card chart "
    "widget icon link view query list"
).split())

# The verbs that open a command: "add ...", "can you rename ...". They only tell a command from
# a noun or a question. What may follow a question is decided below, without a list of verbs.
_ASKED_WORDS = (r"fix|add|implement|build|create|change|update|rename|remove|replace|refactor|make"
                r"|write|patch|introduce|integrate|bump|upgrade|migrate|rewrite|sua|doi|khac phuc"
                r"|viet lai|tao|repair|edit|delete|drop|xoa|lam(?! sao\b| the nao\b)|cap nhat"
                r"|trien khai|bo sung|thay|chuyen|tach|gop|nang cap")
_LATER_WORDS = (r"send|show(?! me\b)|display|support|export|import|develop|enable|allow|validate|reject"
                r"|move|split|convert|turn|redesign|handle|switch|store")
# Accented text only, like ACCENTED_FEATURE_PATTERN: unaccented "them" is English.
ACCENTED_CHANGE_PATTERN = ("(?:^|[.;:,?!\\n\u2014\u2013]\\s*|\\b(?:h\u00e3y|gi\u00fap|r\u1ed3i|v\u00e0"
                           "|c\u0169ng|sau \u0111\u00f3|gi\u00fap t\u00f4i|gi\u00fap m\u00ecnh) )th\u00eam\\b")

_SENTENCE = r"(?:^|[.;:,?!\n]\s*)"
# "sao luu" (back up) and "sao chep" (copy) open with the Vietnamese word for "why".
_SAO = r"sao(?! (?:luu|chep)\b)"
_QUESTION_LEAD = r"^(?:(?:hi|hey|hello|so|ok|okay|and|also)[,!]? +)*"
QUESTION_PATTERNS = (
    _QUESTION_LEAD + r"(?:why|how|what|which|where|who|does|is (?:it|there|this|that)|are there"
    r"|do (?:we|you|i)|should (?:we|i)|when (?:is|does|do|did|will)|lam (?:sao|the nao)|co nen"
    r"|the nao|cach nao|tai sao|vi sao|" + _SAO + r")\b",
    r"\bco cach nao\b|\bis there (?:a|any) way\b",
)
# Asking for a cause, not merely asking something.
WHY_PATTERNS = (
    r"(?:" + _SENTENCE + r"|\b(?:tell me|explain|understand|know|check|see|and|so) )"
    r"(?:why|how come|what(?:'s| is)? (?:causes?|causing|wrong|broke|breaks))\b",
    r"\b(?:tai sao|vi sao)\b|^" + _SAO + r"\b",
)
FAILURE_PATTERN = (
    r"\b(?:fail\w*|errors?|broken|breaks?|broke|crash\w*|bugs?|wrong|hang(?:s|ing)?|stuck"
    r"|times? ?out|timed out|slow|flaky|exceptions?|does(?:n't| not) work|(?:not|stopped) working"
    r"|do(?:es)? nothing|nothing happens|loi|hong|sap|treo|cham|khong chay|khong hoat dong|that bai)\b"
)
INVESTIGATE_PATTERNS = (
    r"(?:" + _SENTENCE + r"|\b(?:please|pls|you|and|also|then|hay|giup|gium) )"
    r"(?:investigate|diagnose|look into|dieu tra)\b",
    r"\b(?:find|figure) out why\b|\bfind the root cause\b",
    r"\btim(?: ra| hieu)? nguyen nhan\b|\btim hieu (?:tai|vi) sao\b",
)

# A request that opens as a question, an investigation or an operation is that kind or
# UNCLASSIFIED, never a tier: its own nouns ("the build step") would fire the build rules.
# It is that kind only when every part of it is recognised as such. The lists below name what
# is harmless, so a change nobody thought to list ("stabilize it") defers instead of passing.
_POLITE = (r"(?:(?:hi|hey|hello|so|ok|okay|and|also|but|then|or|now|just|please|pls"
           r"|(?:can|could|would|will) you|(?:i|we) (?:want|need|would like) to|i'd like to"
           r"|help me(?: to)?|let'?s|hay|ban|toi|minh|em|anh|giup|gium|cho|xem|kiem tra|muon|biet)\b[,:!]? +)*")
# "build fails" and "export, import" name things; they do not ask for them.
_COMMAND = (r"^" + _POLITE + r"(?:" + _ASKED_WORDS + r"|" + _LATER_WORDS + r")\b(?!\s*,)"
            r"(?! (?:is|are|was|were|fails|failed|does|doesn't|keeps|broke|breaks|crashes|crashed|hangs|takes)\b)")
_ASKS = (r"^" + _POLITE + r"(?:(?:(?:tell|show) me|let me know|explain|understand|know|check|see|find out"
         r"|figure out|look (?:at|into)) )?(?:(?:why|how|what|who|whose)\b"
         # Not a relative clause: "..., which should be blue".
         r"|which\b(?! (?:is|are|should|must|needs?|has|can|could|will|would)\b)"
         r"|(?:where|when) (?:is|are|was|were|do|does|did|will|should|can)\b"
         r"|(?:is|are|was|were|does|did|has) \w|do (?:we|you|i|they)\b|should (?:we|i)\b"
         r"|investigate\b|diagnose\b|look into\b|find the root cause\b"
         r"|(?:tai sao|vi sao|" + _SAO + r"|lam sao|lam the nao|the nao|cach nao|co cach nao|co nen"
         r"|dieu tra|tim(?: ra| hieu)? nguyen nhan|tim hieu (?:tai|vi) sao)\b)")
# Also opens a question, but not one the read-only rules answer.
_ALSO_ASKS = (r"^" + _POLITE + r"(?:explain|describe|walk me through|tell me|let me know|find out|figure out"
              r"|(?:isn't|aren't|wasn't|doesn't|didn't)|(?:can|could|would|will) (?!you\b|we\b|i\b)\w"
              r"|should (?:the|it|this|that|they|our|my|there)|(?:check|see) (?:if|whether))\b")
# Vietnamese can put the question word after the subject, or last: "sua loi nay the nao?".
_VI_SUBJECT_WHY = r"^(?:[\w-]+ ){0,3}(?:tai|vi) sao\b"
_ASKS_LATE = r"\b(?:the nao|ra sao|la gi|de lam gi)\b|\bo dau(?=\s*(?:[?]|$))|" + _VI_SUBJECT_WHY

_PART_BREAK = (r"[;?!\n,()&|\u2026\u2014\u2013]|[.:]+(?=\s|$)| --? | \+ "
               r"|\b(?:and|then|va|roi|sau do|dong thoi)\b")
# "so slow" and "but fail in CI" go on with the question; "so optimize it" does not.
_QUESTION_BREAK = (_PART_BREAK + r"|\b(?:so|but|also|plus)\b(?= (?!(?:in|on|at|for|from|with|by|of|to|into|after"
                   r"|before|when|if|while|because|that|than|as|not|is|does|do)\b)[\w-]+"
                   r" (?:it|this|that|them|these|those|the|an?|my|our|your)\b)")
_LIST = r"(?:(?:, [\w-]+)+,?)? "
ONE_QUESTION = (
    # "how do I add, edit and delete users": the verbs share one question.
    (r"\b(how (?:(?:do|can|could|should|would) (?:i|we|you)|to) [\w-]+)" + _LIST + r"(?:and|or) [\w-]+", r"\1"),
    # "how do auth and billing talk": the verb is still to come, so "and" joins the subject.
    (r"^(" + _POLITE + r"(?:(?:why|how|what|when|where) )?(?:do|does|did) (?:(?:the|our|my|your) )?"
     r"(?!(?:it|this|that|these|those|they|i|we|you|he|she|there)\b)[\w-]+)" + _LIST + r"and ", r"\1 "),
    (r"\bbetween (?!these\b|those\b|them\b)([^,.;:?!\n]{1,40}?) and ", r"between \1 "),
)
_SYMPTOM = (r"^(?:(?:the|our|my|this|that|an?) (?:[\w-]+ ){1,3}?|[\w-]+ )(?:is|are|was|were|keeps?|fails|failed"
            r"|crashes|crashed|hangs|broke|breaks|does(?:n't| not)|stopped|times out)\b")
_NOUN_PHRASE = r"^(?:the|its|their|our|my|your|his|her|not)\b(?!.*\b(?:should|must|needs?|wants?|has to|have to|is to)\b)"
_HARMLESS = (r"^(?:(?:and|but|also|please|pls) )*(?:thanks|thank you|thx|cam on|any ideas?|just curious|no rush"
             r"|(?:make |with )?no (?:code |file )?(?:changes?|edits?)"
             r"|(?:do not|don't|without) (?:chang(?:e|ing)|edit(?:ing)?|fix(?:ing)?|touch(?:ing)?)"
             r"(?: (?:anything|it|the code|any (?:code|files?)|code|files?))?(?: yet)?"
             r"|(?:it|this|that) (?:worked|works|used to work|happens|happened|started|fails|failed|broke)"
             r"(?: (?:fine|before|yesterday|today|locally|now|again|sometimes|every time|last week))*)$")
# A request for work that needs no break before it, or is itself worded as a question.
_INFORMS = r"(?!(?:tell|explain|check|see|look|investigate|diagnose|find out|figure out|show me|describe|let me know)\b)"
ASKS_FOR_WORK_PATTERNS = (
    r"(?<!how )(?<!what )(?<!where )(?<!when )\b(?:can|could|will) you " + _INFORMS + r"\w",
    r"\b(?:please|pls) " + _INFORMS + r"\w",
    r"\b(?:you mind|go ahead|make sure|let'?s|giup|gium|how about|what about|why not|why don't (?:we|you)"
    r"|what if (?:we|you)|what (?:i|we) (?:want|need)|what you can do|(?:once|after|before|while) you)\b",
    FAILURE_PATTERN + r" (?:" + _ASKED_WORDS + r") (?:it|this|them|no|di|lai)\b",
)
_ACCENTED_ASK_FOR_WORK = "\\S (?:h\u00e3y|h\u1ed9)\\b"

# An operation is a git, deploy, data or server verb that opens the request AND takes a
# git, deploy or data object: "merge uat into main", not "merge the two dropdowns".
_OPERATION_LEAD = (r"^(?:(?:please|pls|now|ok|okay|then|just|hay|lam on|(?:can|could|would|will) you"
                   r"|(?:giup|gium)(?: (?:toi|minh|em|anh))?)[,:]? +)*")
# A following code noun turns the object into something to edit: "the database helper".
_NOT_CODE = (r"(?!\s+(?:page|screen|button|list|view|form|component|dropdown|menu|template|selector"
             r"|picker|dialog|helper|function|method|class|module|code|client|wrapper|column|field"
             r"|script|job|pipeline|config\w*|file|step|workflow|logs?|notes?|seeds?)\b)")
_ENVIRONMENT = r"(?:prod|production|staging|uat|dev|live)"
# A branch name counts only where the phrase ends on it, so "merge the main and
# sidebar menus" is not a merge of main.
_BRANCH = (r"(?:(?:the|our|my) )?(?:branch )?(?:main|master|develop|dev|uat|staging|prod|production"
           r"|release|origin(?:/[\w./-]+)?|(?:feat|fix|hotfix|release|chore)/[\w./-]+)"
           r"(?=$|\s*[.,;!?]| (?:branch|into|onto|to|from|with|vao|now|first|please|roi"
           r"|and (?:push|deploy|release|tag|delete))\b)")
_GIT_THING = (r"(?:(?:the|this|that|these|my|our|all) )?(?:[\w/.#-]+ )??"
              r"(?:branch(?:es)?|commits?|pr|mr|pull request|merge request)\b" + _NOT_CODE)
_CHANGES = r"(?:it|this|that|these|them|everything|(?:(?:the|my|our) )?(?:latest|changes|code|work|fix|tag))"
# Vietnamese puts the modifier after the noun: "nhanh hien tai" is "the current branch".
# The modifiers are a closed list, so "nhanh else len dau ham" stays a code move.
_VI_BRANCH = (r"(?:nhanh|branch)(?: (?:hien tai|nay|do|moi|dang lam|cua (?:toi|minh|em|anh)"
              r"|main|master|develop|dev|uat|staging|[\w.-]+/[\w./-]+))?")
_RUNNING_THING = r"(?:app|service|backend|frontend|site|website|api|server|build|main|uat|staging|prod|production)"

OPERATION_PATTERNS = tuple(_OPERATION_LEAD + pattern for pattern in (
    r"(?:merge|rebase|cherry-?pick|gop|tron)(?: (?:" + _GIT_THING + r"|#\d+|nhanh\b|" + _BRANCH + r")"
    r"|[^.,;]{0,60}? (?:into|onto|vao) " + _BRANCH + r")",
    r"(?:push|pull) (?:" + _GIT_THING + r"|(?:(?:" + _CHANGES + r"|" + _VI_BRANCH
    + r") )?(?:(?:to|from|len) )?" + _BRANCH
    + r"|" + _CHANGES + r" (?:to|from) (?:the )?(?:remote|github|gitlab)\b)",
    r"day (?:(?:code|commit|" + _VI_BRANCH + r") )*len " + _BRANCH,
    r"commit(?: and push\b| (?:(?:the|my|these|all|this) )?(?:changes?|files?|work|code)\b|$)",
    r"(?:open|create|raise|make|tao|mo) (?:(?:a|an|the|mot) )?(?:draft )?"
    r"(?:pr|mr|pull request|merge request)\b" + _NOT_CODE,
    r"(?:deploy|redeploy|release|publish|ship|trien khai|phat hanh)(?: [\w./#-]+){0,4}?"
    r" (?:to|on|len) (?:the )?(?:" + _ENVIRONMENT + r"|server)\b",
    r"(?:deploy|redeploy) (?:(?:it|this)\b|(?:(?:the|our) )?(?:(?:latest|new) )?"
    + _RUNNING_THING + r"\b" + _NOT_CODE + r")",
    r"(?:release|publish|tag) (?:(?:the )?(?:version )?v?\d+\.\d+|the (?:release|package)\b" + _NOT_CODE + r")",
    r"(?:roll ?back|revert) (?:" + _GIT_THING + r"|(?:(?:the|this|that|our) )?(?:(?:last|latest|previous) )?"
    r"(?:deploy(?:ment)?|release|merge|migration|prod|production|staging)\b" + _NOT_CODE + r")",
    r"(?:restart|reboot|khoi dong lai) (?:(?:the|our|a) )?(?:[\w-]+ )??"
    r"(?:server|service|container|database|db|pod|cluster|worker|instance)s?\b" + _NOT_CODE,
    r"(?:drop|truncate|wipe|delete|xoa)(?: (?:the|all|our|old|merged|stale))* (?:[\w-]+ )??"
    r"(?:branch(?:es)?|tags?|database|db|nhanh)\b" + _NOT_CODE,
    r"(?:back ?up|restore|sao luu|khoi phuc)\b[^.,;]{0,30}?"
    r"\b(?:database|db|data|du lieu|snapshot|backup)\b" + _NOT_CODE,
    r"(?:run|apply|chay) (?:(?:the|all|pending) )*(?:(?:database|db) )?migrations?\b" + _NOT_CODE,
))
# What may follow an operation and still ask for no file edit.
_OPERATION_BREAK = (_PART_BREAK + r"|\b(?:so|but|also|plus|please|pls|once|after|before|when|while|until|if|with|by"
                    r"|including|(?:can|could) you|(?:sau |truoc )?khi|kem|voi)\b")
_OPERATION_END = _OPERATION_BREAK + r"|/| (?=(?:or|them|" + _ASKED_WORDS + r"|" + _LATER_WORDS + r")\b)"
_STILL_THE_OPERATION = (
    r"^(?:(?:to|on|len) )?" + _BRANCH + r"$",
    r"^(?:push|pull|deploy|redeploy|release|tag|merge|publish|ship|commit|rebase|delete|drop|remove)"
    r"(?: (?:it|them|that|this))?(?: now)?$",
    r"^(?:(?:all|the) )*(?:ci|qa|tests?|checks?|builds?|pipeline|gates?|reviews?|it) (?:(?:is|are|has|have|been) )*"
    r"(?:pass(?:es|ed)?|green|done|finish(?:es|ed)|completed?|approved|succeeds?|xanh)$",
    r"^(?:--?[\w-]+|(?:a )?(?:squash|merge commit|fast-forward))$",
    r"^(?:(?:a|the) )?(?:[\w-]+ )?(?:message|title|description)(?: [\"'].*)?$",
    _HARMLESS,
)
_NAMES_AN_EDIT = r"^\s*(?:" + _ASKED_WORDS + r")\b(?![/-])|^\s*\w+ing\b|\b(?:readme|changelog|release notes)\b"
# An operation in one clause and an edit in another, in either order, is mixed work.
_CLAUSE_BREAK = r"[.;,?!\n]+(?=\s|$)|\b(?:and|then|also|plus|roi|va|sau do|dong thoi)\b"
# "delete it" after a merge belongs to the merge, and "make sure" edits nothing.
_EDIT_CLAUSE = (_OPERATION_LEAD + r"(?:(?:and|also) )*(?!make sure\b)"
                r"(?!(?:delete|drop|remove) (?:it|them|that|this)\b)"
                r"(?:" + _ASKED_WORDS + r"|" + _LATER_WORDS + r"|tang (?:version|phien ban))\b")

# A symptom report, or a part that brings its own infrastructure.
FEATURE_DOUBT_PATTERNS = (
    r"\b(?:does nothing|do nothing|nothing happens|does(?:n't| not) work|(?:not|stopped) working|is broken)\b",
    r"\bits own (?:database|service|deployment)\b",
)

BACKEND_PATTERN = r"\b(?:apis?|endpoints?|s3|webhooks?|jobs?|database|postgres(?:ql)?|totp|auth|authentication|csv)\b"
FRONTEND_PATTERN = r"\b(?:dialogs?|ui|tables?|screens?|buttons?|forms?|qr codes?|notifications?|profile)\b"
