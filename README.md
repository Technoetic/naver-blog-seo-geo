# 네이버 블로그 SEO·GEO for Aside

<div align="center">
  <a href="https://github.com/Technoetic/naver-blog-seo-geo/releases/tag/v0.2.0"><img src="docs/art/badge-release.svg" alt="v0.2.0 릴리스"></a>
  <a href="https://docs.aside.com/help/side-panel"><img src="docs/art/badge-aside.svg" alt="Aside 데스크톱 사이드 패널"></a><br>
  <a href="#install"><img src="docs/art/badge-installer.svg" alt="자동 설치에 필요한 Python 3.9 이상"></a>
</div>

**Aside 오른쪽 채팅에서 `/naver-blog` 하나로 새 글을 쓰고, 기존 문단을 고치고, 내 글이 AI 답변에 얼마나 인용됐는지 해석할 수 있습니다.** 블로그 글을 열고 <kbd>/naver-blog</kbd> → <kbd>Tab</kbd>을 누른 뒤 이렇게 요청해 보세요.

> 이 글에서 근거가 약한 문장을 찾아서 첫 문단을 다시 써 줘.

[설치하기](#install) · [프롬프트 예시](#prompts) · [인용률 계산 예시](#citation)

![Aside 채팅 명령 /naver-blog. 네이버 블로그 초안 작성, 문단 검토, 성과 해석을 지원합니다.](docs/art/hero.svg)

<a name="prompts"></a>

## ✍️ 사이드 패널에서 글 쓰고 고치기

1. **다룰 글을 연결합니다.** 기존 글이라면 Aside 입력창에 해당 페이지의 제목과 호스트가 붙어 있는지 확인하세요. 새 글은 주제와 메모만으로 시작할 수 있습니다.
2. **명령을 선택합니다.** `/naver-blog`를 입력하고 **Skills** 목록에서 **Naver Blog**를 클릭하거나 <kbd>Tab</kbd>을 누르세요.
3. **원하는 결과를 적어 전송합니다.** 스킬이 한국어로 채팅에 답하면, 사용할 문장을 골라 네이버 편집기로 복사하세요.

| 하고 싶은 일 | 명령을 선택한 뒤 입력할 프롬프트 |
|---|---|
| 새 글 쓰기 | 창가에 놓을 허브 화분을 처음 고르는 사람을 위한 글을 써 줘. 직접 재배한 경험은 없어. |
| 기존 글 검토·수정 | 이 글에서 공공기관의 기준과 내 관찰이 섞인 부분을 찾아 줘. 뜻을 보존하면서 그 문단도 고쳐 줘. |
| 성과 해석 | 질문을 10회 확인했고 2회는 접속 오류였어. AI 답변이 뜬 건 5회, 그중 내 글을 인용한 건 2회야. 인용률은 얼마야? |

> [!TIP]
> 어디부터 고칠지 막막하면 글을 연결하고 명령만 보내세요. 먼저 손볼 대목을 짚어 줍니다. 비공개 초안을 읽을 수 없을 때는 검토할 문단을 채팅에 붙여 넣으세요.

<a name="install"></a>

## 📦 설치 및 업데이트

Aside 데스크톱에서 사용할 프로필로 한 번 로그인하세요. [최신 릴리스](https://github.com/Technoetic/naver-blog-seo-geo/releases/latest)에서 **Source code (zip)**을 받아 압축을 풉니다. Windows에서 Python 3.9 이상이 설치되어 있다면, 압축을 푼 폴더에서 PowerShell을 열어 두 줄을 실행하세요.

```powershell
py -3 install.py
py -3 install.py --check
```

> [!IMPORTANT]
> Aside 프로필이 여러 개라면 `aside account status`로 사용할 계정의 ID를 확인해 설치와 검증에 같은 ID를 지정하세요. 아래는 ID가 `u0`인 경우입니다.

```powershell
py -3 install.py --account u0
py -3 install.py --account u0 --check
```

**v0.1.0에서 업데이트**할 때도 같은 설치 명령을 사용하세요. 설치기가 이전 공식 스킬 파일을 확인해 단일 스킬로 통합합니다.

> [!CAUTION]
> 설치기가 직접 수정한 스킬과 이름이 충돌한다고 알리면 해당 폴더를 스킬 경로 밖으로 옮겨 백업한 뒤 다시 실행하세요. 수동으로 파일을 덮어쓰면 작성해 둔 프롬프트를 잃을 수 있습니다.

<details>
<summary><strong>Python 없이 새로 설치하거나 명령이 보이지 않을 때</strong></summary>

**수동 설치**는 저장소의 `skills/naver-blog` 폴더를 해당 Aside 계정의 `skills/user` 아래로 복사하면 됩니다. Windows에서 `u0`의 설치 파일은 `%USERPROFILE%\.aside\u\0\skills\user\naver-blog\SKILL.md`입니다.

**명령이 보이지 않으면** 설치에 사용한 계정 ID와 현재 창의 프로필을 확인하고 새 채팅에서 `/naver-blog`를 다시 입력하세요. 계속 보이지 않으면 Aside 설정의 **Skills**에서 스킬 이름과 활성 상태를 확인하세요. 사용자 스킬은 기기별로 저장됩니다. [Aside 사이드 패널](https://docs.aside.com/help/side-panel) · [기기별 데이터](https://docs.aside.com/help/devices) · [스킬 변경 기록](https://docs.aside.com/changelog/components)

</details>

<a name="citation"></a>

## 📊 내 글의 AI 인용률 읽기

**시연용 예시.** 질문을 10회 확인했습니다. 접속 오류가 2회였고, 정상 확인한 8회 중 AI 답변은 5회 표시됐습니다. 그중 2회에서 답변이 내 글을 직접 연결했습니다.

<details open>
<summary><strong>Aside 입력 예시와 관측 기록</strong></summary>

| 기존 글의 도입부를 검토할 때 | 인용률 예시에 사용한 10회 관측 |
|:---:|:---:|
| <picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/art/workflow.png"><img src="docs/art/workflow.gif" alt="기존 글 열기 → /naver-blog 선택 → 도입부 검토 요청 → 채팅 답변 확인"></picture> | <img src="docs/art/observations.svg" alt="시연용 예시. 접속 오류 2회, AI 답변 없음 3회, 답변에 내 글 링크 없음 3회, 직접 인용 2회"> |

</details>

| 알고 싶은 것 | 분모에 포함하는 관측 | 직접 인용 비율 |
|---|---|---|
| 정상적으로 확인한 질문 중 내 글을 직접 연결한 비율은? | AI 답변이 없었던 3회를 포함한 유효 관측 8회 | **2/8 = 25%** |
| AI 답변이 떴을 때 내 글을 출처로 제시한 비율은? | AI 답변이 표시된 5회 | **2/5 = 40%** |

```math
\begin{aligned}
\text{유효 관측 기준 인용률} &= \frac{\text{직접 인용}}{\text{전체 시도} - \text{측정 실패}} = \frac{2}{10-2} = 25\% \\
\text{AI 답변 표시 기준 인용률} &= \frac{\text{직접 인용}}{\text{AI 답변 표시}} = \frac{2}{5} = 40\%
\end{aligned}
```

<details>
<summary><strong>관측 한 건을 분류하는 방법</strong></summary>

```mermaid
flowchart TD
    attempt["질문 한 번 확인"]:::base -->|접속 오류 등 측정 실패| error["분모에서 제외"]:::muted
    attempt -->|정상 확인| valid["유효 관측에 1건"]:::valid
    valid -->|AI 답변 없음| done["유효 관측으로 기록 완료"]:::base
    valid -->|AI 답변 있음| shown["답변 표시에 1건"]:::valid
    shown -->|내 글의 직접 링크 있음| cited["직접 인용에 1건"]:::cited
    shown -->|내 글의 직접 링크 없음| other["직접 인용 0건"]:::base
    classDef base fill:#131621,stroke:#94A3B8,color:#F1F5F9
    classDef muted fill:#3A250D,stroke:#FFBB54,color:#FFF1CF
    classDef valid fill:#083344,stroke:#38BDF8,color:#E0F2FE
    classDef cited fill:#063B34,stroke:#00F5D4,color:#CCFBF1,stroke-width:2px
```

</details>

> [!NOTE]
> 한 답변에 같은 게시글 링크가 여러 번 나와도 직접 인용은 한 건입니다. 계산하려는 분모가 0이면 해당 인용률은 ‘산출 불가’입니다. [스킬 본문](skills/naver-blog/SKILL.md)

> [!WARNING]
> 네이버가 보여 주는 채널 전체 누적 인용수를 개별 글의 인용 횟수로 쓰면 집계 범위가 달라집니다. 위의 25%와 40%는 예시에 든 질문과 관측에만 해당합니다. [네이버 AI 브리핑 인용수 안내](https://help.naver.com/service/30056/contents/25217?lang=ko)

## 🔎 글을 검토하는 기준

제목에서 독자가 풀 문제를 밝히고 첫 문단에는 답과 적용 조건을 함께 적습니다. 직접 겪은 일과 외부 자료의 기준을 구분하고, 문단 하나만 인용해도 대상·시점·단위를 알 수 있게 고칩니다. 검색 노출, 검색 유입, AI 출처 연결, 문의·구매는 각 지표의 집계 범위에서 해석합니다. [네이버 검색 콘텐츠 작성 가이드](https://m.blog.naver.com/naver_search/224296857688) · [검색 노출 분석 안내](https://help.naver.com/service/23038/contents/14624) · [공정위 추천·보증 심사지침](https://www.law.go.kr/LSW/admRulInfoR.do?admRulSeq=2100000280130)

<details>
<summary><strong>🗂️ 저장소 파일과 역할</strong></summary>

<!-- md-viz:start:repo-tree -->
```text
naver-blog-seo-geo/              ← Aside용 네이버 블로그 스킬
├── docs/                        ← 문서 자료
│   └── art/                     ← README에 표시하는 시각 자료
│       ├── badge-aside.svg      ← Aside 사용 환경 배지
│       ├── badge-installer.svg  ← Python 설치 요건 배지
│       ├── badge-release.svg    ← 릴리스 버전 배지
│       ├── hero.svg             ← 명령과 주요 기능 안내
│       ├── observations.svg     ← AI 인용 관측 예시
│       ├── workflow.gif         ← 사이드 패널 사용 순서
│       └── workflow.png         ← 사용 순서 정지 이미지
├── skills/                      ← Aside에서 불러올 스킬
│   └── naver-blog/              ← 단일 명령 /naver-blog
│       └── SKILL.md             ← 글 작성·검토·인용 분석 지침
├── tests/                       ← 설치기 테스트
│   └── test_install.py          ← 설치·업데이트·사용자 파일 보호 테스트
├── .gitattributes               ← Git 줄바꿈 규칙
├── .gitignore                   ← Git 추적 제외 목록
├── install.py                   ← 프로필별 설치 및 검증
└── README.md                    ← 사용 예시와 설치 안내
```
<!-- md-viz:end:repo-tree -->

</details>
