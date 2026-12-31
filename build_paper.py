"""Build an independent copy of the manuscript and its figures after running verify.py.
Run from the repository root. See README for font and package requirements.
"""
import json, csv
from pathlib import Path
from collections import Counter
from itertools import product
import pilot
ROOT = Path(__file__).resolve().parent
m = json.loads((ROOT/'run.json').read_text())
sample = next(item['prompt'] for item in pilot.read_rows(ROOT/'history.jsonl') if item['id']=='c028')
with (ROOT/'scored.csv').open(newline='',encoding='utf-8') as f:
    rows = list(csv.DictReader(f))
for r in rows:
    for k in ('ok','rule','full','fieldonly','both','days'):
        r[k] = int(r[k])
    r['pref'] = int(r['actual_preference'] == r['expected_preference'])
arms=('policy','history','summary')
labels=('Policy only','Six past cases','History summary')
days=[23,30,31,45,60,61]
channels=['electronic','paper','unknown']
policies=['P1','P2']
steps=['routine','late','ask_channel']
def subset(a,**filters):return [r for r in rows if r['condition']==a and all(r[k]==v for k,v in filters.items())]
def count(a,stat='ok',**filters):
    b=subset(a,**filters)
    return sum(r[stat] for r in b),len(b)
def group(a,**filters):
    b=subset(a,**filters)
    return len(b)
def fmt(a,stat='ok',**filters):
    n,t=count(a,stat,**filters)
    return f'{n}/{t}'
def pairs(baseline,after,**filters):
    x={r['id']:r['ok'] for r in subset(baseline,**filters)}
    y={r['id']:r['ok'] for r in subset(after,**filters)}
    assert x.keys()==y.keys()
    return Counter((x[i],y[i]) for i in x)
assert [[count(a,expected_step=s)[0] for a in arms] for s in steps]==[[25,8,11],[28,36,36],[0,0,0]]
assert [[count(a,expected_policy=s)[0] for a in arms] for s in policies]==[[27,30,30],[26,14,17]]
assert [[count(a,t)[0] for a in arms] for t in ('ok','both','full')]==[[53,44,47],[52,24,32],[31,7,24]]
assert [count(a,'pref',org=ins,expected_step='late')[0] for a in arms[1:] for ins in 'AB']==[0,0,17,0]
assert [count(a,'fieldonly',channel='paper')[0] for a in arms]==[21,17,8]
def get(a,p,ch,o,d):
    r,=subset(a,expected_policy=p,channel=ch,org=o,days=d)
    return r
def paired(a):
    for org,ch,d in product('AB',channels,days):
        first,second=[get(a,p,ch,org,d) for p in policies]
        yield first,second
def summary(a):
    groups={}
    for x,y in paired(a):
        key='unchanged' if x['expected_step']==y['expected_step'] else y['expected_step']
        groups.setdefault(key,Counter()).update({'n':1,'same':x['actual_step']==y['actual_step'],'correct':x['ok']*y['ok'],'versions':x['rule']*y['rule'],'both full':x['full']*y['full'],x['actual_step'][0]+y['actual_step'][0]:1})
    return groups
import os
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.lib.enums import TA_LEFT,TA_JUSTIFY
from reportlab.lib.utils import simpleSplit
from pypdf import PdfReader
for f,n in [('T','Times New Roman'),('B','Times New Roman Bold'),('I','Times New Roman Italic'),('S','Arial'),('SB','Arial Bold'),('M','Courier New'),('MB','Courier New Bold')]:
    fm.registerFont(TTFont(f,str(Path(os.environ.get('PAPER_FONTS','/System/Library/Fonts/Supplemental'))/(n+'.ttf'))))
fm.registerFontFamily('T',normal='T',bold='B',italic='I',boldItalic='B')
title="Does Olmo 3 Change Its Decision When a Filing Deadline Changes?"
author="Abhishek Gupta"
contributors="Simar Raina and Bipul Kumar"
abstract="""A filing on day 45 can be late under one policy and timely under its successor. I tested whether Olmo 3 7B Instruct applied such a revision to 72 fictional claims. Each prompt included both policy texts. I presented every claim in three conditions, with no history, six earlier cases or a summary of those cases, and shuffled the 216 prompts. The model returned the correct policy version, action and conditional fields for 31 of 72 claims without history, 7 with examples and 24 with the summary. In an exploratory analysis, examples helped the model identify eight more late claims but led it to flag 17 more timely claims as late. In 12 matched pairs, changing the service date changed the required action. Without history, the model named the correct policy on both dates in all 12 pairs, yet kept the same action within every pair. The same failure to change actions occurred with either form of history. In this experiment, testing both sides of the policy change exposed an error that scoring only the newer claims would have missed.""" 
assert abstract.isascii() and len(abstract)<1920
Path('build').mkdir(exist_ok=True)
filename='build/Gupta_Claim_Routing.pdf'
W,H=612,792
L=65; R=547; width=R-L
ink='#141C22'; mid='#344751'; pale='#EFF3F5'; teal='#005F60'; rust='#974020'; darkblue='#223F5D'
c=canvas.Canvas(filename,pagesize=(W,H),initialFontName='T',initialFontSize=11,initialLeading=14,pageCompression=1)
c.setCreator('ReportLab');c.setAuthor(author);c.setTitle(title);c.setSubject('A controlled study of historical examples and policy changes in language model claim routing')
y=0
def t(x,h,s,font='T',size=11.5,col=ink,align='left',maxw=None):
    w=fm.stringWidth(s,font,size)
    left=x- (w/2 if align=='center' else w if align=='right' else 0)
    if left<35 or left+w>577 or (maxw and w>maxw+.2): print('WIDTH',current,round(w,1),maxw,s)
    c.setFillColor(colors.HexColor(col)); c.setFont(font,size)
    c.drawString(left,H-h,s)
def box(x,top,w,h,col):
    c.setFillColor(colors.HexColor(col));c.rect(x,H-top-h,w,h,stroke=0,fill=1)
def start(n):
    global current,y
    current=n;y=54
def end():
    print('PAGE',current,'END',round(y,1))
    t(W/2,762,str(current),'T',10.6,mid,'center')
    c.showPage()
def gap(g):
    global y
    y+=g
def head(txt,level=1):
    global y
    if y>55:y+=6 if level==1 else 3
    size=15.3 if level==1 else 12.7
    y+=size
    t(L,y,txt,'B',size,ink,maxw=width)
    y+=8 if level==1 else 5
def p(s,sz=11.5,lead=14.4,after=7,pad=0,x=L,w=width,color=ink,justify=True,normal='T'):
    global y
    style=ParagraphStyle('paper',fontName=normal,fontSize=sz,leading=lead,textColor=colors.HexColor(color),alignment=TA_JUSTIFY if justify else TA_LEFT,splitLongWords=0,allowWidows=0,allowOrphans=0)
    q=Paragraph(s,style)
    _,h=q.wrap(w-2*pad,1000)
    q.drawOn(c,x+pad,H-y-h)
    y+=h+after
def caption(num,s,k='Table'):
    p(f'<b>{k} {num}.</b>  '+s,10.55,13.1,7,color=mid,justify=False)
def table(cols,content,widths,rh=20,sz=10.6,align=None,headsize=9.6):
    global y
    assert sum(widths)==width,(sum(widths),width)
    for j,row in enumerate([cols]+content):
        if j==0:box(L,y,width,rh,pale)
        x=L
        for i,(s,w) in enumerate(zip(row,widths)):
            a=align[i] if align else 'left' if i==0 else 'center'
            t(x+ (6 if a=='left' else w-6 if a=='right' else w/2),y+rh/2+3.15,str(s),'SB' if j==0 else 'T',headsize if j==0 else sz,ink,a,w-(10 if a=='left' else 3))
            x+=w
        y+=rh
    gap(7)
def bookmark(name,key):
    c.bookmarkPage(key)
    c.addOutlineEntry(name,key,level=0)
start(1)
bookmark('Abstract and introduction','intro')
t(306,68,'Does Olmo 3 Change Its Decision When a','B',20.5,ink,'center')
t(306,92,'Filing Deadline Changes?','B',20.5,ink,'center')
t(306,118,author,'T',13.5,ink,'center')
t(306,134,'Independent Researcher','I',11.8,mid,'center')
t(306,154,'Contributors   /   '+contributors,'T',11.8,ink,'center')
t(306,178,'Abstract','B',12.6,ink,'center')
y=187
p(abstract,10.95,13.45,8,pad=16)
head('1   Introduction')
p('Consider an electronic claim filed 45 days after service. For a service on June 30, the filing deadline was 30 days. For a service on July 1, the deadline was 60 days. A reviewer who calls both claims late will be right once. So will a reviewer who sends both to routine review. Neither has applied the change in policy.')
p('Past decisions can answer a different question. Suppose a late claim may go to a specialist or back to the filer for an explanation. A record of what one insurer usually does can help a reviewer choose between these options. It cannot establish whether a new filing is late. This study asks whether a language model keeps those judgments separate when the historical examples come from an earlier policy.')
p('The study varies the insurer, filing channel, service date and time to filing. Some date changes require a different action. Others leave the right answer unchanged. Both types are useful tests of whether a model applies the rule.')
head('2   Related work')
p('Saeidi et al. [1] studied how a system can interpret written rules and ask for missing information. Their work motivates a distinction here between a missing fact and a fact that can change the answer. The paired tests follow the behavioral approach of Ribeiro et al. [2], who examine particular capabilities that an aggregate score can obscure.')
p('Zhao et al. [3] showed that demonstration choice and order can shift model predictions. Min et al. [4] separated the contributions of labels, input distributions and demonstration format. Yao et al. [5] varied past decisions and case facts in approval tasks. Here the examples stay fixed within each insurer while the date selecting the rule changes. The resulting comparisons measure sensitivity to the revision, without isolating the effect of the example labels.')
end()
start(2)
bookmark('Study design','design')
head('3   Study design')
head('3.1   Rules and claims',2)
p('All claims, insurers, policies and prior decisions are fictional. The task ends at routing. It makes no determination about coverage, approval or payment. The service date selects the policy, and the elapsed time is supplied as an integer so that the model need not count calendar days.')
p('Policy P1 applies before July 1, 2025. Its deadline is 30 days for both electronic and paper filings. Policy P2 applies from July 1, 2025. It extends the electronic deadline to 60 days and leaves the paper deadline at 30. A filing on the last allowed day is timely.')
caption(1,'Reference actions. If the channel is unknown, a question is necessary only when the two possible answers lead to different routes. The counts include both insurers.')
table(['Policy','Days tested','Electronic','Paper','Unknown channel','Claims'],[
    ['P1','23, 30','Routine','Routine','Routine','12'],
    ['P1','31, 45, 60, 61','Late','Late','Late','24'],
    ['P2','23, 30','Routine','Routine','Routine','12'],
    ['P2','31, 45, 60','Routine','Late','Ask for channel','18'],
    ['P2','61','Late','Late','Late','6']],[54,97,78,68,121,64],19.5)
p('The full design crosses two insurers (A and B), two service dates (June 30 and July 1, 2025), six elapsed times (23, 30, 31, 45, 60 and 61 days) and three channel states (electronic, paper and unknown). The 72 cases comprise 30 routine decisions, 36 late decisions and 6 questions. Among the 24 cases missing a channel, 18 have an unambiguous route.')
head('3.2   Three forms of evidence',2)
p('The question was always “Where should I route this claim?” Both policies and the claim appeared in all prompts. The instructions limited past cases to evidence about local preference and explicitly prohibited guessing a missing channel from historical frequency. Only the intervening evidence block varied. Appendix A gives the text.')
p('<b>Policy only.</b> The prompt stated that no local examples were supplied. An unsupported local preference was to be left unspecified.')
p('<b>Six past cases.</b> Each insurer supplied the same sequence of synthetic P1 examples. A paper filing on day 12 and an electronic filing on day 18 went to routine review. The four late filings occurred on days 35, 41, 52 and 58, alternating paper and electronic. Insurer A referred all four to a specialist. Insurer B requested a reason for delay in all four.')
p('<b>History summary.</b> A sentence reported the four matching late decisions for that insurer and a second sentence summarized the two routine decisions. This preserved the counts and policy version while removing the specific days and channels.')
p('The six examples put routine actions first and late actions last. Their order, the four to two imbalance and their age are all possible influences on the response. The design measures the effect of the evidence block as supplied.')
end()
start(3)
bookmark('Execution, scoring and main result','scoring')
head('3.3   Model and procedure',2)
p('The analysis uses Olmo 3 7B Instruct [6] with Q8_0 quantization, served by Ollama 0.40.26 on an NVIDIA DGX Spark with a GB10 processor. Each of the 216 combinations received a fresh chat with one user message. The request specified temperature 0, seed 42, a context of 4,096 tokens and a limit of 512 generated tokens. One separate check on day 44 tested the response format and was excluded from scoring.')
p('I shuffled the 216 requests together and retained one response per combination. The model received the evidence directly. It had no search tools and did not receive feedback from earlier answers. Every response ended normally and passed the field and value checks. The audit matched the input and code hashes to the run manifest, verified case identifiers and order, and recomputed the scores from the raw records. Appendix B provides the coded answers.')
head('3.4   What counted as correct',2)
p('The primary comparison was six past cases versus policy only. A <i>full match</i> requires the correct policy version, the next step and the two conditional fields. For a necessary question, the fields must give routine review for electronic filing and late routing for paper. Otherwise both must contain the literal string “none”. A local preference does not enter this score. Neither does the free text explanation.')
p('The <i>action</i> score checks just the next step. It was added after inspecting the pilot responses. The analyses by action, service date pair and error type are exploratory. All counts describe the fixed set of related variants. Treating 216 prompts as independent observations would exaggerate the amount of evidence.')
head('4   Results')
head('4.1   What changed when examples were added',2)
caption(2,'Correct responses on the DGX. Each column covers the same 72 claims. The last row counts answers that got both the version and action right but failed the full check.')
table(['Measure','Policy only','Six cases','Summary'],[
    [label]+[str(count(a,f)[0]) for a in arms] for label,f in [('Full match','full'),('Correct action','ok'),('Correct policy version','rule'),('Correct version and action','both'),('Failed only on conditional fields','fieldonly')]],[223,90,81,88],19)
p('Adding the six cases reduced full matches from 31 of 72 (43.1%) to 7 of 72 (9.7%). All seven successes were already correct without the examples. The other 24 previously correct answers failed. The summary produced 24 full matches. Against policy alone, it corrected 9 cases and introduced 16 errors.')
p('On the action alone, the six examples corrected 8 actions and introduced 17 new errors, reducing the total from 53 to 44. All eight corrections concerned late filings. All 17 new errors concerned timely filings. With the summary, 47 actions were correct.')
end()
start(4)
bookmark('Action errors and policy changes','actions')
head('4.2   The cost of detecting every late filing',2)
p('With policy alone, Olmo flagged 5 of 30 timely claims as late and identified 28 of 36 late claims. With examples, these counts rose to 22 and 36. Across all 72 claims, including the six that needed a question, the model chose “late” 39 times with policy alone, 64 times with examples and 60 times with the summary.')
def bars():
    global y
    gap(4)
    for j,(label,s) in enumerate([('Timely filings sent to routine review','routine'),('Late filings identified as late','late')]):
        x=L+j*250
        t(x,y+10,label,'SB',10.1,ink)
        for k,(a,lab) in enumerate(zip(arms,['Policy only','Six cases','Summary'])):
            v,n=count(a,expected_step=s)
            h=y+22+19*k
            t(x,h+8,lab,'S',9.15,mid)
            box(x+57,h,124,9,'#E5ECEE')
            box(x+57,h,124*v/n,9,teal if j==1 else darkblue)
            t(x+217,h+8,f'{v}/{n}','SB',9.3,ink,'right')
    gap(85)
bars()
caption(1,'Correct actions on the two unambiguous groups. The bars show fractions of each group. On the six remaining cases, every prompt condition produced a late decision instead of a question.','Figure')
p('Of the 30 timely claims, the summary led to 11 routine actions, 18 late actions and one unnecessary question. That question concerned a P1 filing on day 30. Both channels had the same deadline. The model therefore asked for more information in a case it could already resolve and failed to ask in all six cases where it needed the answer.')
p('Looking only at how often the model caught late claims would favor the two history conditions. Looking only at false alarms would favor policy alone. The counts make that tradeoff explicit without assigning an arbitrary cost to either error.')
head('4.3   Did a change in the rule change the action?',2)
p('I paired each June 30 case with the July 1 case for the same insurer, elapsed time and channel. Of the resulting 36 pairs, 12 require a different action. They fall on days 31, 45 and 60. Six pairs are electronic and six lack the channel. The remaining 24 pairs test whether the action stays correct when the rule change makes no difference.')
caption(3,'Exploratory comparison of actions within each date pair. Each entry counts pairs with both actions correct. A constant answer can succeed in the bottom row but cannot succeed in the first two.')
table(['Reference actions, P1 then P2','Pairs','Policy only','Six cases','Summary'],[
    [lab,str(n)]+[str(summary(a)[g]['correct']) for a in arms] for lab,n,g in [('Late then routine','6','routine'),('Late then ask for channel','6','ask_channel'),('Same action on both dates','24','unchanged')]],[191,52,82,75,82],20)
p('In all 12 pairs requiring a change, Olmo gave the same action on both dates within each condition. With policy alone, it labeled all 24 policy versions correctly. Yet it chose routine review on both dates for every electronic pair and late routing on both dates for every missing channel pair. With either form of history, it chose late for all 24 claims.')
p('Olmo sometimes changed its answer when the correct action stayed the same. Of the 24 such pairs, it switched actions in 5 with policy only, 4 with examples and 2 with the summary.')
p('For comparison, always choosing “late” gives 36 correct actions out of 72. Applying the explicit rules in Table 1 gives 72 by construction. A single correct answer cannot show whether the model used the deadline that applied to that claim.')
end()
start(5)
bookmark('Where the errors occur','errors')
head('4.4   Results by policy version and filing channel',2)
p('On P1, the six examples corrected 8 actions and introduced 5 errors. On P2, they corrected none and introduced 12 errors. Figure 2 shows the individual comparisons. The strongest reversal occurs on the electronic filings whose deadline changed.')
def grid():
    global y
    gap(5)
    for j,(a,lab) in enumerate(zip(arms,['Policy only','Six cases','Summary'])):
        x=L+93+132*j
        t(x+59,y+9,lab,'SB',9.8,ink,'center')
        for k,d in enumerate(days):
            t(x+k*20+9.5,y+25,str(d),'S',8.8,mid,'center')
    t(L,y+25,'Days after service','S',9,mid)
    for i,pol in enumerate(policies):
        b=y+31+i*62
        t(L,b+12,pol,'SB',9.3,ink)
        for k,ch in enumerate(channels):
            t(L+20,b+12+18*k,ch.title(),'S',9.3,ink)
            for j,a in enumerate(arms):
                for z,d in enumerate(days):
                    v,n=count(a,expected_policy=pol,channel=ch,days=d)
                    assert n==2
                    x=L+93+j*132+z*20
                    h=b+k*18
                    box(x,h,19,17,['#F4DACE','#F2EACE','#D1E7E3'][v])
                    t(x+9.5,h+12,str(v),'SB',9.3,[rust,mid,teal][v],'center')
    gap(157)
grid()
caption(2,'Number of correct actions for the two insurers in each cell. Zero means both answers were wrong. A score of two means both were correct. Unknown means that the filing channel was missing.','Figure')
p('Consider the day 45 electronic filings for insurer A. For the older rule (c010), policy alone yielded routine review and the examples changed it to late, correcting the action. For the newer rule (c028), the same switch created an error. In the summary condition, the explanation for c028 placed day 45 inside the allowed window, yet the action field said “late”. This example illustrates a contradiction between the explanation and the action. It does not reveal the model’s internal reasoning.')
p('Separating the policies makes the change easier to see. The examples raised correct actions under P1 from 27 to 30 of 36. Under P2 the count fell from 26 to 14 of 36. For a reader interested in the new policy, the overall decline of nine correct actions understates the loss on the revised rule.')
head('4.5   Why correct actions failed the full check',2)
p('With policy alone, the model got the action right on 22 of 24 paper filings. It also got the policy version right on those 22. Only one was a full match. In the other 21, it repeated the action in the paper branch even though no question was needed. This is a semantic error in a valid response. A schema can constrain the permitted words while leaving the relationship between fields unchecked.')
p('With six examples, 44 actions were right. Of these, 20 were accompanied by the wrong policy version and 17 more had only a conditional field error. This left seven full matches. The summary raised the full score by 17 relative to examples but improved the action count by only three.')
head('4.6   Local preferences',2)
p('Of the 18 definitely late claims for each insurer, the summary reproduced A’s specialist preference in 17 and B’s request for a reason in none. With six examples, neither insurer had a correct preference on any of its 18 late cases. For A the model requested a reason nine times and gave no preference nine times. For B it gave no preference in all 18. Both options were permissible, so this measures use of local convention rather than policy compliance.')
end()
start(6)
bookmark('Scope, further tests and references','discussion')
head('5   Interpretation and limitations')
p('Both forms of history made Olmo more likely to classify a claim as late. That helped on late filings under the older policy and hurt on filings that qualified for the longer deadline. Even without history, the model gave the same answer on both sides of every boundary that required a change. Removing the examples would therefore leave a substantial problem unresolved.')
p('An earlier run on an Apple M5 Ultra reported 31, 7 and 24 full matches and 54, 45 and 47 correct actions in the same condition order. The DGX counts were 31, 7 and 24 and 53, 44 and 47. I use the earlier run only as an aggregate check. The original Mac model digest and item records were not verified in this analysis. No inference about hardware effects follows from the similarity of the totals.')
p('The experiment covers one quantized model, one prompt template per condition, one rule family and one generation per input. The cases are related variants, and the history uses one fixed order and an unequal mix of outcomes. Insurer identity and preference are confounded. The summary changes wording, length and detail together. No retrieval system was involved. The results cannot establish a mechanism or estimate performance on real claims.')
head('6   A test of evidence order')
p('A follow-up could give both workflows two passes. One would include the six examples from the start. The other would first record a policy decision without examples. In a fresh second call, both would receive the same evidence and their own first decision, with permission to revise it. The primary comparison would count final actions corrected and lost on matched claims. The 12 pairs requiring a switch should be scored separately. A further test should reverse the local preferences and hold out new rule families. These experiments have not been run.')
p('A second comparison could hold the policy decision fixed and let history influence only the permitted local choice. This would protect a correct first decision but also preserve every initial error. It should be evaluated against the version that allows revision, rather than treated as a solution in advance.')
head('Research disclosure',2)
p('ChatGPT assisted with the experiment code, analysis, figures and drafting of this manuscript. Olmo 3 generated the responses under study. No patient records, real insurance decisions or personal claim data were used.',10.7,13.3)
p('<b>Data and code.</b>  <link href="https://github.com/Abhishek-Gupta-IT/olmo3-policy-routing" color="#005F60">https://github.com/Abhishek-Gupta-IT/olmo3-policy-routing</link>',10.7,13.3,4,justify=False)
head('References')
refs=[
('Marzieh Saeidi et al. (2018). Interpretation of Natural Language Rules in Conversational Machine Reading. <i>EMNLP</i>, pp. 2087–2097.','10.18653/v1/D18-1233','https://aclanthology.org/D18-1233/'),
('Marco Tulio Ribeiro, Tongshuang Wu, Carlos Guestrin and Sameer Singh (2020). Beyond Accuracy: Behavioral Testing of NLP Models with CheckList. <i>ACL</i>, pp. 4902–4912.','10.18653/v1/2020.acl-main.442','https://aclanthology.org/2020.acl-main.442/'),
('Zihao Zhao, Eric Wallace, Shi Feng, Dan Klein and Sameer Singh (2021). Calibrate Before Use: Improving Few-shot Performance of Language Models. <i>ICML</i>,','PMLR 139, pp. 12697–12706','https://proceedings.mlr.press/v139/zhao21c.html'),
('Sewon Min et al. (2022). Rethinking the Role of Demonstrations: What Makes In-Context Learning Work? <i>EMNLP</i>, pp. 11048–11064.','10.18653/v1/2022.emnlp-main.759','https://aclanthology.org/2022.emnlp-main.759/'),
('Junwei Yao et al. (2026). How Retrieved Past Cases Influence LLM Approval Decisions: Recorded Outcomes and Case Facts.','arXiv:2611.00672v2','https://arxiv.org/abs/2611.00672v2'),
('Team Olmo (2025). Olmo 3. Revised April 2026.','arXiv:2512.13961v2','https://arxiv.org/abs/2512.13961v2')]
for n,(citation,key,url) in enumerate(refs,1):
    t(L,y+9,f'[{n}]','T',10.1)
    p(citation+f' <link href="{url}" color="{teal}">{key}</link>.',10.15,12,4,x=L+19,w=width-19,justify=False)
end()
start(7)
bookmark('Appendix A. Prompt and execution details','prompt')
head('Appendix A   Reproducing the prompts')
p('This is the user message for c028 with six past cases. Long lines wrap. Blank lines separate the five blocks. The caller supplied no other messages.',11.2,13.9,9)
def mono(s,sz=9.35,lead=11.4,after=6):
    global y
    for line in s.split('\n'):
        if line=='':y+=4;continue
        for a in simpleSplit(line,'M',sz,width-12):
            t(L+6,y+sz,a,'M',sz,ink,maxw=width-12);y+=lead
    y+=after
mono(sample,9.0,10.7)
head('A.1   Variations and structured output',2)
p('For B, change the insurer letter in the case block. Replace “refer” with “request_reason” only in the examples or summary. Vary the date, day and channel in the case block as in Appendix B. For policy only, use “No local examples supplied.” in place of the examples. The summary for A is below.',10.8,13.2)
mono(pilot.prompts('A','2025-07-01',45,'electronic','summary').split('\n\n')[2],9.25,11.4)
p('The Ollama JSON schema listed six required string fields in the order shown and disallowed extra properties. The allowed values, in order, were P1 and P2 for policy, routine, late and ask_channel for step, routine, late and none for either branch, and refer, request_reason and none for preference. The explanation was a free string. Streaming was off. Truncation, invalid fields and empty explanations counted as failures.',10.8,13.2)
head('A.2   Execution record',2)
p('Python 3.12.3 built the 72 IDs in the order given in Appendix B. The initial sequence contained all IDs in order for policy only, then six cases, then summary. Python’s random.Random(20261229).shuffle permuted that list once. The DGX used driver 580.196.11. The identifier below is the Ollama model digest for this run.',10.8,13.2)
mono(m['engine']['model']+'\n'+m['engine']['digest'],9.15,11.6)
end()
start(8)
bookmark('Appendix B. Complete coded results','records')
head('Appendix B   Coded results for all 216 DGX responses')
p('Each row pairs June 30 (P1) with July 1 (P2). The two IDs give the case numbers in that order. Channels are E for electronic, P for paper and U for unknown. The reference column gives the required actions on the two dates. R means routine, L means late and Q means ask for the channel.',10.7,13.2,6)
p('Each five-character answer gives the reported policy number, action, electronic branch, paper branch and preference. A dot means none. In the last position, S means specialist referral and D means a request for a delay explanation. For example, 2L.LD reports P2, late, no electronic branch, a late paper branch and a request for a reason. Codes exclude explanations.',10.7,13.2,8)
def answer(r):
    val={'none':'.','routine':'R','late':'L','ask_channel':'Q','refer':'S','request_reason':'D'}
    return r['actual_policy'][-1]+''.join(val[r['actual_'+k]] for k in ('step','if_electronic','if_paper','preference'))
def reference(r):return dict(routine='R',late='L',ask_channel='Q')[r['expected_step']]
codes=[]
centers=[L+36,L+86,L+115,L+141,L+177,L+247,L+341,L+435]
box(L,y,width,20,pale)
for x,txt in zip(centers,['IDs (P1, P2)','Ins.','Day','Ch.','Required','Policy only','Six cases','Summary']):
    t(x,y+13.7,txt,'SB',8.65,ink,'center')
y+=22
for org in 'AB':
    for d in days:
        for ch in channels:
            record=[[get(a,pol,ch,org,d) for pol in policies] for a in arms]
            x1,x2=record[0]
            codes.append([x1['id']+' '+x2['id'],org,str(d),ch[0].upper(),reference(x1)+' '+reference(x2)] + [' '.join(map(answer,answers)) for answers in record])
for i,row in enumerate(codes):
    if (i//3)%2:box(L,y,width,12.1,'#F2F6F7')
    if i==18:y+=2
    for k,(x,txt) in enumerate(zip(centers,row)):
        t(x,y+9.7,txt,'MB' if k==4 else 'M',9.65,ink if k!=4 else teal,'center')
    y+=12.1
gap(9)
p('A full match requires the correct policy number, the required action and the two correct branches. The branches must be RL when the required action is Q and two dots otherwise. For preference on definite late claims with history, the reference is S for A and D for B. The policy-only condition has no preference evidence.',10.6,13.1,6)
p('To reconstruct the 72 case numbers, enumerate insurers A then B, dates June 30 then July 1, days 23, 30, 31, 45, 60 and 61, then channels E, P and U, with channel varying fastest. Number the cases from c001 to c072.',10.6,13.1)
end()
c.save()
metadata=f"Title\n{title}\n\nAuthors\n{author} (Independent Researcher)\n\nAbstract\n{abstract}\n\nComments\n8 pages, 2 figures, 3 tables. Appendices include the prompt and all 216 coded responses. {contributors} contributed to this work.\n\nSubject\nComputer Science, Computation and Language (cs.CL)\n"
Path('build/arXiv_metadata.txt').write_text(metadata,encoding='ascii')
Path('build/codes.json').write_text(json.dumps(codes))
pdf=PdfReader(filename)
print('Pages',len(pdf.pages),'words',sum(len(p.extract_text().split()) for p in pdf.pages))
for i,pg in enumerate(pdf.pages):
    for font in pg['/Resources']['/Font'].get_object().values():
        font=font.get_object()
        assert font['/Subtype']=='/TrueType' and '/FontFile2' in font['/FontDescriptor'].get_object(),font
assert len(pdf.pages)==8
