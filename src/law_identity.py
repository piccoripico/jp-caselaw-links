"""Index unambiguous catalogue evidence, without guessing between enactments."""
from collections import defaultdict
from datetime import date
import re
import unicodedata

from .source_inputs import require


# 昭和23年法律第123号（旧麻薬取締法）は本則に続けて第64条以降を附則とする。
SUPPLEMENTARY_ARTICLE_LAWS = {
    ('NDL_LAW_INDEX', '0000040210'): dict(
        egov_law_id='323AC0000000123',
        start_article=64,
        confirmed_articles=('65', '74'),
    ),
}



def normalized(text):
    return ''.join(unicodedata.normalize('NFKC', text or '').split())


TITLE_CHARACTERS = str.maketrans(',舉飮檢廳廰繩藥會輛勞關應國醫處爲經濟戰兒縣收', '、挙飲検庁庁縄薬会両労関応国医処為経済戦児県収')


def title_key(name):
    title = normalized(name).translate(TITLE_CHARACTERS).replace('聯合国', '連合国')
    title = re.sub(r'(?<=第)[一二三四五六七八九](?=条|者)', decimal, title)
    return re.sub('ニ関スル法律$', 'に関する法律', title)


def decimal(match):
    text = match[0]
    digits = '〇一二三四五六七八九'
    if text == '元':
        return '1'
    if not any(c in '千百十' for c in text):
        return ''.join(str(digits.index(c)) for c in text)
    total = part = 0
    for c in text:
        if c in digits:
            part = digits.index(c)
        else:
            total += (part or 1) * {'十':10,'百':100,'千':1000}[c]
            part = 0
    return str(total + part)


def number_key(value):
    text = normalized(value).strip('()')
    text = re.sub(r'[〇一二三四五六七八九十百千]+(?=年|号)|元(?=年)', decimal, text)
    return re.sub(r'\d+月\d+日|[、・第]', '', text)


def promulgated(number):
    match = re.match(r'\(?(明治|大正|昭和|平成|令和)(元|\d+)年(?:(\d+)月(\d+)日)?',normalized(number))
    if not match:
        return None
    era,year,month,day = match.groups()
    start = {'明治':1867,'大正':1911,'昭和':1925,'平成':1988,'令和':2018}
    year = start[era]+int(year.replace('元','1'))
    return date(year,int(month),int(day)).isoformat() if month else str(year)


SUCCESSIONS = {
    '刑訴法': ('刑事訴訟法','大正11年法律75号','昭和23年法律131号','1949-01-01'),
    '民訴法': ('民事訴訟法','明治23年法律29号','平成8年法律109号','1998-01-01'),
    '破産法': ('破産法','大正11年法律71号','平成16年法律75号','2005-01-01'),
}


AMENDMENT_TARGETS = {
    '関税法': ('明治32年法律61号', {'昭和25年法律117号', '昭和27年法律198号'}),
    '法人税法': ('昭和22年法律28号', {'昭和26年法律274号', '昭和29年法律38号',
                                  '昭和34年法律80号', '昭和37年法律45号'}),
}


# Only the verified direction of an omnibus amendment or repeal is transferable.
# Conservative automatic selection intervals, not dates of applicability.
HISTORICAL_NAMES = {
    '執行吏執行等手続規則': ('執行官手続規則', '昭和28年最高裁判所規則25号', '1954-01-01', '1966-07-01'),
    '民訴規則': ('民事訴訟規則', '昭和31年最高裁判所規則2号', '1957-01-01', '1996-12-17'),
    '衆議院議員選舉法': ('衆議院議員選挙法', '大正14年法律47号', '1947-05-03', '1950-05-01'),
    '麻藥取締法': ('麻薬取締法', '昭和23年法律123号', '1948-07-10', '1953-03-17'),
}


VERSION_TARGETS = {
    ('所得税法','before_amendment','昭和29年法律52号'): ('所得税法の一部を改正する法律','昭和22年法律27号'),
    ('所得税法','before_amendment','昭和37年法律67号'): ('国税通則法の施行等に伴う関係法令の整備等に関する法律','昭和22年法律27号'),
    ('物品税法','before_amendment','昭和37年法律48号'): ('物品税法','昭和15年法律40号'),
    ('入場税法','before_amendment','昭和37年法律50号'): ('入場税法の一部を改正する法律','昭和29年法律96号'),
    ('労働組合法','before_amendment','昭和24年法律174号'): ('労働組合法','昭和20年法律51号'),
    ('厚生年金保険法','before_amendment','昭和25年法律47号'): ('社会保険医療協議会法','昭和16年法律60号'),
    ('国税徴収法','before_amendment','昭和34年法律147号'): ('国税徴収法','明治30年法律21号'),
    ('所得税法','before_amendment','昭和24年法律76号'): ('所得税法等の一部を改正する法律','昭和22年法律27号'),
    ('所得税法','before_amendment','昭和25年法律71号'): ('所得税法の一部を改正する法律','昭和22年法律27号'),
    ('所得税法','before_amendment','昭和28年法律173号'): ('所得税法の一部を改正する法律','昭和22年法律27号'),
    ('所得税法','before_amendment','昭和28年法律91号'): ('開拓融資保証法','昭和22年法律27号'),
    ('所得税法','before_amendment','昭和40年法律33号'): ('所得税法','昭和22年法律27号'),
    ('法人税法','before_amendment','昭和40年法律34号'): ('法人税法','昭和22年法律28号'),
    ('法例','before_amendment','平成1年法律27号'): ('法例の一部を改正する法律','明治31年法律10号'),
    ('物品税法','before_amendment','昭和24年法律286号'): ('物品税法の一部を改正する法律','昭和15年法律40号'),
    ('物品税法施行規則','before_amendment','昭和35年政令225号'): ('物品税法施行規則の一部を改正する政令','昭和15年勅令150号'),
    ('結核予防法施行令','before_amendment','平成4年政令359号'): ('結核予防法施行令の一部を改正する政令','昭和26年政令142号'),
    ('警察法','before_amendment','昭和29年法律162号'): ('警察法','昭和22年法律196号'),
    ('酒税法','before_amendment','昭和28年法律6号'): ('酒税法','昭和15年法律35号'),
    ('関税法','before_amendment','昭和29年法律61号'): ('関税法','明治32年法律61号'),
    ('食糧管理法施行令','before_amendment','昭和22年政令330号'): ('食糧管理法施行令','昭和17年勅令592号'),
    ('食糧管理法施行令','before_amendment','昭和24年政令226号'): ('食糧管理法施行令の一部を改正する政令','昭和22年政令330号'),
    ('都市計画法','before_amendment','昭和29年法律120号'): ('土地区画整理法施行法','大正8年法律36号'),
    ('不動産登記法','before_amendment','昭和35年法律14号'): ('不動産登記法の一部を改正する等の法律','明治32年法律24号'),
    ('不動産登記法','before_amendment','昭和46年法律99号'): ('民法の一部を改正する法律','明治32年法律24号'),
    ('不動産登記法','before_amendment','昭和58年法律51号'): ('建物の区分所有等に関する法律及び不動産登記法の一部を改正する法律','明治32年法律24号'),
    ('旧破産法','repeal','平成16年法律75号'): ('破産法','大正11年法律71号'),
    ('旧都市計画法','repeal','昭和43年法律100号'): ('都市計画法','大正8年法律36号'),
    ('入場税法','repeal','昭和23年法律110号'): ('地方税法','昭和15年法律44号'),
    ('酒税法','before_amendment','昭和24年法律43号'): ('酒税法等の一部を改正する法律','昭和15年法律35号'),
    ('会社更生法','before_amendment','昭和42年法律88号'): ('会社更生法等の一部を改正する法律','昭和27年法律172号'),
    ('関税法','after_amendment','昭和23年法律107号'): ('所得税法の一部を改正する等の法律','明治32年法律61号'),
    ('農地調整法施行令','after_amendment','昭和21年勅令556号'): ('農地調整法施行令の一部を改正する勅令','昭和21年勅令38号'),
}


PREDECESSOR_NUMBERS = {
    '不動産登記法': '明治32年法律24号',
    '不正競争防止法': '昭和9年法律14号',
    '会社更生法': '昭和27年法律172号',
    '信託法': '大正11年法律62号',
    '労働組合法': '昭和20年法律51号',
    '国民健康保険法': '昭和13年法律60号',
    '国籍法': '明治32年法律66号',
    '少年法': '大正11年法律42号',
    '河川法': '明治29年法律71号',
    '著作権法': '明治32年法律39号',
    '行政不服審査法': '昭和37年法律160号',
    '警察法': '昭和22年法律196号',
    '都市計画法': '大正8年法律36号',
    '酒税法': '昭和15年法律35号',
    '酒税法施行令': '昭和28年政令27号',
    '銀行法': '昭和2年法律21号',
    '関税法': '明治32年法律61号',
    '麻薬取締法': '昭和23年法律123号',
}

ENACTMENT_YEAR = r'(?:明治|大正|昭和|平成|令和)(?:元|\d+)'
ENACTMENT_SERIAL = r'[^\d()号第]+第?\d+号'
SERIAL_DATE = rf'{ENACTMENT_YEAR}(?:年(?:\d{{1,2}}月(?:\d+日)?)?|(?=法律|勅令|政令|厚生省令))'
PARENTHETICAL_NUMBER = re.compile(SERIAL_DATE + ENACTMENT_SERIAL)
LEADING_NUMBER = re.compile(rf'({PARENTHETICAL_NUMBER.pattern})(.*)')


NUMBERED_CHARACTERS = str.maketrans('鬪發', '闘発')
NUMBERED_ALIASES = {
    '明治22年法律34号': ('決闘罪ニ関スル件', {'決闘ニ関スル件', '決闘に関する件'}),
    '昭和22年勅令1号': ('公職に関する就職禁止、退職等に関する勅令', {'公職追放令'}),
    '昭和20年勅令542号': ('「ポツダム」宣言ノ受諾ニ伴ヒ発スル命令ニ関スル件', {
        'ポツダム宣言ノ受諾ニ伴ヒ発スル命令ニ関スル件',
        'ポツダム宣言の受諾に伴い発する命令に関する件',
    }),
}


def numbered_title_key(text):
    name = title_key(text).translate(NUMBERED_CHARACTERS).replace('に基づく', 'に基く')
    return re.sub(r'[〇一二三四五六七八九十]+(?=年|月|日)', decimal, name)


def numbered_title_matches(number, title, official):
    name = numbered_title_key(title)
    target = numbered_title_key(official)
    if name == target:
        return True
    if '年法律' in number:
        expanded = re.sub(r'(?:の?一部改正法律|の一部改正|中改正法律|改正法)$', 'の一部を改正する法律', name)
        if expanded == target:
            return True
    if '年条約' in number and name.endswith(('条約', '協定')):
        return name + '及び関係文書' == target
    alias = NUMBERED_ALIASES.get(number)
    return alias is not None and target == alias[0] and name in alias[1]


class Catalogue:
    def __init__(self, rows):
        self.by_name = defaultdict(set)
        self.by_number = defaultdict(set)
        self.laws = {}
        self.alias_pairs = set()
        self.title_variants = defaultdict(set)
        self.designations = {}
        self.successors = {}
        for key, title, number in rows:
            require(key not in self.laws and re.fullmatch('[0-9]{10}', key), 'Invalid or duplicate NDL identifier')
            self.laws[key] = (title, number)
            if title:
                self.add_title(title, key)
            if number:
                self.by_number[number_key(number)].add(key)

    def add_title(self, name, key):
        self.by_name[normalized(name)].add(key)
        self.title_variants[title_key(name)].add(key)

    def index_titles(self, db):
        pair_ids = defaultdict(set)
        for key, visible in db.execute('select ndl_law_id,visible_row_text_raw from result_row'):
            titles = {self.laws[key][0]}
            for group in re.findall('［旧名称：([^］]+)］', visible):
                for former in group.split(','):
                    self.add_title(former, key)
                    titles.add(former.strip())
            for group in re.findall('〔通称：([^〕]+)〕', visible):
                for alias in group.split(','):
                    alias = alias.strip()
                    self.add_title(alias, key)
                    for title in titles:
                        if title and alias:
                            pair_ids[title, alias].add(key)
        self.alias_pairs = {pair for pair, ids in pair_ids.items() if len(ids) == 1}

    def index_designations(self, designations):
        for label,numbers in designations.items():
            name = normalized(label)
            require(name and name not in self.designations and numbers, 'Ambiguous catalogue rule')
            keys = set()
            for number in numbers:
                candidates = self.by_number.get(number_key(number),())
                require(len(candidates)==1, 'Missing or nonunique enactment')
                keys.update(candidates)
            require(len(keys)==len(numbers),'Repeated enactment')
            self.designations[name] = keys

    def index_successors(self, rows):
        titles = {title:set() for title, *_ in SUCCESSIONS.values()}
        for code,title,number in rows:
            if title in titles:
                titles[title].add((code,number_key(number)))
        self.successors.clear()
        for label,(title,prior,current,start) in SUCCESSIONS.items():
            matches = titles[title]
            if len(matches) != 1:
                continue
            code,number = next(iter(matches))
            if not code or number != number_key(current):
                continue
            old = self.by_number.get(number_key(prior),set())
            new = self.by_number.get(number,set())
            if len(old) != 1 or len(new) != 1 or old == new:
                continue
            key = next(iter(new))
            if self.designations.get(label) == old | new and self.laws[key][0] == title:
                self.successors[label] = (start,key)

    def numbered_identity(self, number, title, decision_date, qualified):
        number = re.sub(rf'^({ENACTMENT_YEAR})(?!\d|年)', r'\1年', number)
        number = number.replace('最高裁規則', '最高裁判所規則')
        month = re.search(r'年(\d{1,2})月(?!\d)', number)
        if month:
            if qualified:
                return None
            number = number[:month.start(1)] + number[month.end():]
        serial = number_key(number)
        ids = self.by_number.get(serial, set())
        if not decision_date or len(ids) != 1 or '太政官' in number:
            return None
        key, = ids
        if title:
            name = title.strip('「」')
            treaty = re.sub(r'条約(\d)条', r'条約第\1条', name)
            # The 1960 treaty change renamed both the act and its orders.
            if treaty.startswith('日本国とアメリカ合衆国との間の安全保障条約第3条') and decision_date >= '1960-06-23':
                return None
            if treaty.startswith('日本国とアメリカ合衆国との間の相互協力及び安全保障条約第6条') and decision_date < '1960-06-23':
                return None
            registered = self.title_variants.get(title_key(treaty), ())
            if key not in self.by_name.get(name, ()) and key not in registered:
                if qualified or not name or not numbered_title_matches(serial, name, self.laws[key][0]):
                    return None
        published = promulgated(self.laws[key][1])
        try:
            stated = promulgated(number)
        except ValueError:
            return None
        if not published or published > decision_date or published == decision_date[:4]:
            return None
        if month and (len(published) != 10 or int(published[5:7]) != int(month[1])):
            return None
        if len(published) == 10 and len(stated) == 10 and stated != published:
            return None
        return ['NDL_LAW_INDEX', key]

    def predecessor(self, title, known, decision_date):
        if len(known) != 1 or title not in PREDECESSOR_NUMBERS:
            return None
        prior = self.by_number.get(PREDECESSOR_NUMBERS[title], set())
        if len(prior) != 1 or prior | known != self.by_name.get(title):
            return None
        current, = known
        start = promulgated(self.laws[current][1])
        if start and len(start) == 10 and decision_date < start:
            return prior
        return None

    def amendment_target(self, name, version, decision_date):
        relation = version.get('relation')
        if not decision_date or relation not in ('before_amendment','after_amendment','repeal'):
            return None
        amendment, = version['qualifying_laws']
        title, number = self.laws[amendment['law_key'][1]]
        serial = number_key(number)
        rule = VERSION_TARGETS.get((name,relation,serial))
        if rule:
            expected_title, target = rule
            if title != expected_title:
                return None
            if relation == 'repeal':
                if version.get('reference_context') != 'before_repeal':
                    return None
                name = name.removeprefix('旧')
        else:
            if relation == 'repeal' or name not in AMENDMENT_TARGETS:
                return None
            target, verified = AMENDMENT_TARGETS[name]
            if title != name + 'の一部を改正する法律' or serial not in verified:
                return None
        parents = self.by_number.get(target, ())
        if len(parents) != 1:
            return None
        key, = parents
        parent, original = self.laws[key]
        start, change = promulgated(original), promulgated(number)
        if parent != name or not start or not change or len(start) != 10 or len(change) != 10:
            return None
        if not start < change <= decision_date:
            return None
        try:
            stated = promulgated(version['qualifier_text'])
        except ValueError:
            return None
        if not stated or not change.startswith(stated):
            return None
        return ['NDL_LAW_INDEX', key]

    def resolve(self, name, number=None, decision_date=None, *, qualified=False, explicit_provision=False):
        title = normalized(name)
        keys = self.by_name.get(title, set())
        known = self.designations.get(title)
        if not number and title in HISTORICAL_NAMES:
            official, serial, start, stop = HISTORICAL_NAMES[title]
            if decision_date and start <= decision_date < stop and not qualified:
                ids = self.by_number.get(serial, ())
                if len(ids) != 1:
                    return None
                key, = ids
                registered, law_number = self.laws[key]
                published = promulgated(law_number)
                if registered == official and published and published <= decision_date and published != decision_date[:4]:
                    return ['NDL_LAW_INDEX', key]
                return None
            # Only the civil procedure abbreviation has a current designation.
            if title != '民訴規則' or not decision_date or decision_date < stop:
                return None
        if number:
            keys = (keys | (known or set())).intersection(self.by_number.get(number_key(number), ()))
            if not keys and title:
                serial = normalized(number).replace('日公布条約', '日条約')
                if PARENTHETICAL_NUMBER.fullmatch(serial):
                    return self.numbered_identity(serial, title, decision_date, qualified)
        elif match := LEADING_NUMBER.fullmatch(title.replace('號', '号')):
            return self.numbered_identity(*match.groups(), decision_date, qualified)
        elif title == '法例' and decision_date and not qualified:
            # The 1890 enactment was repealed before it came into force.
            first = self.by_number.get('明治23年法律97号', set())
            second = self.by_number.get('明治31年法律10号', set())
            if (decision_date < '1898-07-16' or len(first) != 1 or len(second) != 1
                    or len(keys) != 2 or keys != first | second):
                return None
            keys = second
        elif title == '人事訴訟法' and decision_date and not qualified and not known:
            current = self.by_number.get('平成15年法律109号', set())
            prior = self.by_number.get('明治31年法律13号', set())
            if len(current) == 1 and keys == current and len(prior) == 1:
                change = promulgated(self.laws[next(iter(current))][1])
                original, prior_number = self.laws[next(iter(prior))]
                if (original == '人事訴訟手続法' and change and len(change) == 10
                        and promulgated(prior_number) and decision_date < change):
                    keys = prior
        elif known and decision_date:
            keys = known
            if not qualified:
                keys = self.predecessor(title, known, decision_date) or known
        elif not keys and decision_date:
            matches = self.title_variants.get(title_key(title), ())
            if not matches and not qualified and title.endswith(('条約','協定')):
                full = title + '及び関係文書'
                matches = self.title_variants.get(title_key(full), ())
                if len(matches) == 1:
                    key, = matches
                    name, serial = self.laws[key]
                    if name != full or '年条約' not in number_key(serial) or self.by_number[number_key(serial)] != {key}:
                        return None
            if len(matches) != 1:
                return None
            key, = matches
            published = promulgated(self.laws[key][1])
            if published and len(published) == 10 and published <= decision_date:
                return ['NDL_LAW_INDEX', key]
            return None
        if decision_date:
            dates = {key:promulgated(self.laws[key][1]) for key in keys}
            if known and not number and any(not d or len(d)==4 for d in dates.values()):
                return None
            for d in dates.values():
                if d and d==decision_date[:4]:
                    return None
            keys = {k for k,d in dates.items() if not d or d<=decision_date}
            if not number and not qualified and len(keys)==2 and title in self.successors:
                start,key = self.successors[title]
                if (decision_date < start and explicit_provision and title in ('刑訴法','民訴法')
                        and key in keys and all(dates[k] and len(dates[k]) == 10 for k in keys)):
                    prior, = keys - {key}
                    return ['NDL_LAW_INDEX', prior]
                if decision_date >= start and key in keys:
                    return ['NDL_LAW_INDEX',key]
        if len(keys) == 1:
            return ['NDL_LAW_INDEX', next(iter(keys))]
        return None


def read_catalogue(db, aliases):
    modes = db.execute("select value from settings where name='mode'").fetchall()
    require(modes == [('full',)], 'NDL full capture required')
    pages = db.execute('select page_no,total_hits,page_count,row_count from result_page order by page_no').fetchall()
    require(pages and all(p[0]==i and p[1]==pages[0][1] and p[2]==len(pages)
                          for i,p in enumerate(pages,1)), 'Incomplete NDL pages')
    observed = list(db.execute('select page_no,count(*),min(row_position),max(row_position),'
                               'count(distinct row_position) from result_row group by page_no order by page_no'))
    require(observed == [(p,n,1,n,n) for p,_,_,n in pages] and
            sum(p[3] for p in pages)==pages[0][1], 'NDL count or position mismatch')
    def rows():
        for key,title,number in db.execute('select ndl_law_id,title_raw,law_number_raw from result_row'):
            yield key,title,number
    catalogue = Catalogue(rows())
    for name, ids in aliases.items():
        for key in ids:
            require(key in catalogue.laws, 'Unknown law in catalogue aliases')
            catalogue.by_name[normalized(name)].add(key)
    return catalogue


def provider_identity(catalogue, name, number, xml):
    names = catalogue.by_name.get(normalized(name), set())
    key = number_key(number)
    if not key.endswith('号'):
        if (xml and name == xml[0] and key and key == number_key(xml[1])
                and len(names)==1):
            return next(iter(names)), 'xml_and_title'
        return None, 'review'
    ids = catalogue.by_number.get(key, set())
    if len(ids)==1:
        law = next(iter(ids))
        return law, 'conflict' if names and law not in names else 'number'
    if len(names & ids)==1:
        return next(iter(names & ids)), 'title_and_number'
    if len(names)==1 and '省令' in key:
        law = next(iter(names))
        official = normalized(catalogue.laws[law][1])
        if '省、' in official and number_key(official.replace('省、','、'))==key:
            return law, 'joint_ministries'
    return None, 'review'
