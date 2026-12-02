# 네이버 블로그 SEO·GEO for Aside

네이버 블로그를 열어 둔 채 Aside 오른쪽 채팅에서 글을 쓰고 검토하는 한국어 스킬 모음입니다. 예를 들어 글 한 편을 열고 `/naver-review`를 선택한 다음 **“첫 문단에서 독자가 답을 얻을 수 있게 고쳐 줘. 수치는 원문과 대조할 것만 짚어 줘.”**라고 입력하세요. 원고와 수정안은 채팅에 표시됩니다.

| 슬래시 명령 | 언제 쓰나요? | 반환하는 내용 |
|---|---|---|
| [`/naver-blog`](skills/naver-blog/SKILL.md) | 새 주제로 글을 쓰거나 내 메모·기존 글을 다듬을 때 | 독자 질문에 답하는 제목과 본문, 발행 전에 확인할 사실 |
| [`/naver-review`](skills/naver-review/SKILL.md) | 초안이나 게시한 글에서 우선 고칠 대목을 찾을 때 | 원문 표현, 수정 이유, 교체 문장. 수치·경험·협찬·출처도 함께 점검 |
| [`/naver-measure`](skills/naver-measure/SKILL.md) | 검색 유입이나 AI 답변의 출처 연결을 해석할 때 | 분자·분모가 보이는 계산과 다음 편집 제안. 데이터가 없으면 빈 관측표 |

## 설치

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

Python 없이 설치하려면 저장소의 `skills` 안에 있는 세 폴더를 해당 Aside 계정의 `skills/user` 아래에 복사하세요. Windows의 `u0` 예시는 다음과 같습니다. 이름이 같은 개인 스킬이 있으면 내용을 먼저 비교하세요. 설치 프로그램은 동일한 파일을 그대로 두며, 내용이 다른 기존 스킬과 충돌하면 알려 줍니다.

```text
%USERPROFILE%\.aside\u\0\skills\user\
  naver-blog\SKILL.md
  naver-review\SKILL.md
  naver-measure\SKILL.md
```

## 오른쪽 채팅에서 사용하기

1. 검토할 네이버 블로그 글을 열고 Aside의 새 채팅을 엽니다. 입력창에 해당 탭의 제목과 `blog.naver.com` 또는 `m.blog.naver.com`이 붙어 있는지 확인하세요. 다른 탭을 보고 있다면 `@`로 검토할 페이지를 지정할 수 있습니다.
2. 입력창에 **`/naver-`**를 입력하고 **Skills** 목록에서 명령을 클릭하거나 방향키로 이동한 뒤 Tab으로 선택합니다. 입력창에 스킬이 붙으면 요청을 이어 쓰고 전송하세요.
3. 비공개 초안이나 편집기 본문을 읽지 못하면 검토할 문단을 채팅에 붙여 넣으세요. 새 글은 페이지 없이도 주제와 메모만으로 시작할 수 있습니다. 초안을 확인한 뒤 원하는 부분을 네이버 편집기에 복사하세요.

### 바로 써 볼 요청

| 먼저 선택할 명령 | 이어서 입력할 프롬프트 |
|---|---|
| `/naver-blog` | “창가에 놓을 허브 화분을 고르는 글을 써 줘. 독자는 처음 키우는 사람이야. 나는 직접 비교 재배하지 않았어.” |
| `/naver-review` | “이 글에서 공공기관의 기준과 작성자의 관찰이 섞인 문장을 찾아 줘. 뜻을 보존한 교체 문장도 써 줘.” |
| `/naver-measure` | “질문 10회를 확인했고 2회는 접속 오류였어. AI 답변이 뜬 건 5회, 그중 내 글이 출처로 연결된 건 2회야. 직접 인용률을 계산해 줘.” |

마지막 예시에서 유효 관측은 8회입니다. 유효 관측 전체를 분모로 잡으면 **2/8 = 25%**, AI 답변이 표시된 경우로 좁히면 **2/5 = 40%**입니다. 네이버 메이트 프로필의 채널 누적 인용수는 별도 항목입니다. [네이버 AI 브리핑 인용수 안내](https://help.naver.com/service/30056/contents/25217?lang=ko)

### 명령이 보이지 않을 때

설치에 사용한 계정 ID와 현재 창의 프로필을 확인하고, 새 채팅에서 `/naver-`를 다시 입력하세요. 계속 보이지 않으면 Aside 설정의 **Skills**에서 스킬 이름과 활성 상태를 확인하세요. Aside의 사용자 스킬은 기기별로 저장됩니다. [Aside 사이드 패널](https://docs.aside.com/help/side-panel) · [기기별 데이터](https://docs.aside.com/help/devices) · [스킬 변경 기록](https://docs.aside.com/changelog/components)

## 편집 기준

검색자가 판단할 수 있도록 본문에 대상·조건·기준일을 남기고, 직접 경험과 외부 자료를 구별합니다. 글을 검토할 때에는 AI가 문단 한 곳을 인용해도 결론의 조건이 살아남는지 살핍니다. 검색 노출, 검색 유입, AI 출처 연결, 문의·구매는 각각 해당 지표의 집계 범위에서 해석합니다. [네이버 검색 콘텐츠 작성 가이드](https://m.blog.naver.com/naver_search/224296857688) · [검색 노출 분석 안내](https://help.naver.com/service/23038/contents/14624) · [공정위 추천·보증 심사지침](https://www.law.go.kr/LSW/admRulInfoR.do?admRulSeq=2100000280130)
