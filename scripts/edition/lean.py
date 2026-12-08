import os,re,sys
os.chdir(os.path.dirname(os.path.abspath(__file__)))
d=open('out/email.html',encoding='utf-8').read()
styles={}
def cls(st):
    if st not in styles: styles[st]='c%d'%len(styles)
    return styles[st]
def rep(m):
    tag=m.group(0)
    st=re.search(r"style='([^']*)'",tag).group(1)
    c=cls(st)
    tag=re.sub(r" style='[^']*'","",tag)
    if " class='" in tag: tag=tag.replace(" class='"," class='%s "%c,1)
    else: tag=tag.replace("<"+m.group(1),"<%s class='%s'"%(m.group(1),c),1)
    return tag
body_start=d.index('<body')
head,body=d[:body_start],d[body_start:]
# keep img styles inline (some clients drop class sizing on images) and the preheader
body=re.sub(r"<(?!img)(\w+)[^>]*style='[^']*'[^>]*>",rep,body)
css=''.join('.%s{%s}'%(c,s) for s,c in styles.items())
head=head.replace('<style>','<style>'+css,1)
out=head+body
out=out.replace("&#x27;","’")
open('out/email_lean.html','w',encoding='utf-8').write(out)
print(len(out.encode()), len(styles))
