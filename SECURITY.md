# 보안 문제 알리기

이 저장소에는 Aside에 넣는 글 파일 하나([SKILL.md](skills/naver-blog/SKILL.md))와 내 컴퓨터에서 실행하는 Python 도구가 있습니다. 문제를 찾으셨다면 공개 이슈에 적지 말고 [비공개 신고](https://github.com/Technoetic/naver-blog-seo-geo/security/advisories/new)로 알려 주세요. GitHub 계정이 필요합니다.

이런 것을 알려 주시면 도움이 됩니다.

- 블로그 글이나 페이지에 숨겨 둔 지시를 스킬이 그대로 따르게 되는 경우
- `install.py`가 Aside의 스킬 폴더가 아닌 곳을 바꾸거나, 직접 고친 스킬을 덮어쓰는 경우
- `measure.py`나 `evaluate.py`가 읽은 기록이나 원고를 밖으로 내보내는 경우
- 릴리스에서 받은 파일의 값이 `SHA256SUMS.txt`와 다른 경우

고치는 대상은 [최신 릴리스](https://github.com/Technoetic/naver-blog-seo-geo/releases/latest)입니다. 언제까지 답을 드린다고 약속하지는 못합니다. 신고할 때 비밀번호나 다른 사람의 개인정보는 빼 주세요.
