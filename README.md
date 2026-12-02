# 네이버 블로그 SEO·GEO for Aside

**Aside 오른쪽 채팅에서 `/naver-blog` 하나로 초안을 쓰고, 글을 고치고, 성과를 해석합니다.** 네이버 블로그 글을 연 뒤 명령을 선택하고 “이 글에서 근거가 약한 문장을 찾아서 첫 문단을 다시 써 줘”처럼 요청하세요. 스킬이 요청과 첨부된 글을 읽고 채팅에 답합니다.

## 사용하기

1. Aside 사이드 패널을 엽니다. 현재 글을 다룰 때는 입력창에 그 페이지의 제목과 호스트가 붙어 있는지 확인하세요. 새 주제라면 바로 시작할 수 있습니다.
2. **`/naver-blog`**를 입력하고 **Skills** 목록에서 **Naver Blog**를 클릭하거나 Tab으로 선택합니다.
3. 하고 싶은 일을 평소처럼 적어 전송하세요. 편집기의 비공개 초안을 읽을 수 없는 경우에는 필요한 문단을 붙여 넣으세요. 결과를 확인한 뒤 원하는 부분을 네이버 편집기로 복사하면 됩니다.

글을 연결하고 명령만 보내면 먼저 손볼 대목을 짚어 줍니다.

| 하고 싶은 일 | 같은 명령 뒤에 입력할 예시 |
|---|---|
| 새 글 쓰기 | “창가에 놓을 허브 화분을 처음 고르는 사람을 위한 글을 써 줘. 직접 재배한 경험은 없어.” |
| 기존 글 검토·수정 | “이 글에서 공공기관의 기준과 내 관찰이 섞인 부분을 찾아 줘. 뜻을 보존하면서 그 문단도 고쳐 줘.” |
| 성과 해석 | “질문을 10회 확인했고 2회는 접속 오류였어. AI 답변이 뜬 건 5회, 그중 내 글을 인용한 건 2회야. 인용률은 얼마야?” |

마지막 예시는 유효 관측 전체 기준 **2/8 = 25%**, AI 답변이 표시된 경우 기준 **2/5 = 40%**입니다. 채널 전체의 누적 인용수는 개별 글의 관측과 따로 해석합니다. [스킬 본문](skills/naver-blog/SKILL.md) · [네이버 AI 브리핑 인용수 안내](https://help.naver.com/service/30056/contents/25217?lang=ko)

## 설치 및 업데이트

Aside 데스크톱에서 사용할 프로필로 한 번 로그인한 뒤 [최신 릴리스](https://github.com/Technoetic/naver-blog-seo-geo/releases/latest)의 **Source code (zip)**을 받아 압축을 풉니다. Python 3.9 이상이 있는 Windows에서는 압축을 푼 폴더에서 PowerShell을 열고 다음 명령을 실행하세요.

```powershell
py -3 install.py
py -3 install.py --check
```

프로필이 여러 개라면 `aside account status`로 사용할 계정의 ID를 확인합니다. 예를 들어 ID가 `u0`이면 다음과 같이 설치하고 확인합니다.

```powershell
py -3 install.py --account u0
py -3 install.py --account u0 --check
```

**v0.1.0에서 업데이트**할 때도 같은 설치 명령을 사용합니다. 설치기가 이전 공식 파일을 확인해 단일 스킬로 통합합니다. 직접 수정한 파일과 충돌한다는 안내가 나오면 해당 폴더를 스킬 경로 밖에 백업한 뒤 다시 실행하세요.

Python 없이 새로 설치할 때는 저장소의 `skills/naver-blog` 폴더를 해당 Aside 계정의 `skills/user` 아래에 복사하세요. Windows에서 `u0`의 설치 파일은 `%USERPROFILE%\.aside\u\0\skills\user\naver-blog\SKILL.md`입니다.

### 명령이 보이지 않을 때

설치에 사용한 계정 ID와 현재 창의 프로필을 확인하고, 새 채팅에서 `/naver-blog`를 다시 입력하세요. 계속 보이지 않으면 Aside 설정의 **Skills**에서 스킬 이름과 활성 상태를 확인하세요. Aside의 사용자 스킬은 기기별로 저장됩니다. [Aside 사이드 패널](https://docs.aside.com/help/side-panel) · [기기별 데이터](https://docs.aside.com/help/devices) · [스킬 변경 기록](https://docs.aside.com/changelog/components)

## 편집 기준

검색자가 판단할 수 있도록 본문에 대상·조건·기준일을 남기고, 직접 경험과 외부 자료를 구별합니다. 글을 검토할 때에는 AI가 문단 한 곳을 인용해도 결론의 조건이 살아남는지 살핍니다. 검색 노출, 검색 유입, AI 출처 연결, 문의·구매는 각각 해당 지표의 집계 범위에서 해석합니다. [네이버 검색 콘텐츠 작성 가이드](https://m.blog.naver.com/naver_search/224296857688) · [검색 노출 분석 안내](https://help.naver.com/service/23038/contents/14624) · [공정위 추천·보증 심사지침](https://www.law.go.kr/LSW/admRulInfoR.do?admRulSeq=2100000280130)
