# 설치·업데이트·제거와 복구

Aside 데스크톱 앱에 `/naver-blog` 스킬을 넣는 방법입니다. 먼저 Aside를 열고, 스킬을 쓸 계정으로 로그인해 주세요. 아래 세 방법 가운데 하나만 하면 됩니다. **이전 버전을 쓰고 있다면 [업데이트하기](#update)부터 봐 주세요.**

| 방법 | 이런 때 고르세요 | 필요한 것 |
|---|---|---|
| [1. 폴더 가져오기](#import) | 처음 설치할 때. Windows와 Mac | 없음 |
| [2. 내용 붙여 넣기](#paste) | 폴더 가져오기가 잘 되지 않을 때 | 없음 |
| [3. 설치 프로그램](#installer) | 백업과 복구까지 명령으로 하고 싶을 때 | Python 3.9 이상 |

> [!NOTE]
> 메뉴 이름은 Aside 2.0.2651.161에 들어 있는 한국어 글자 파일과 [Aside 공식 도움말](https://docs.aside.com/help/connectors-and-skills)에서 옮겼습니다(2026년 12월 24일). 화면이 영어라면 괄호 안의 이름을 찾으세요. **가져오기(1번)와 붙여 넣기(2번) 화면을 직접 눌러 보는 시험, 설치한 새 스킬을 Aside에서 `/naver-blog`로 불러 보는 시험은 아직 하지 못했습니다.** 설치 프로그램(3번)은 시험용 폴더에서 설치하고, 업데이트하고, 제거하고, 복구해 보았습니다. 화면이 설명과 다르거나 막히면 [이슈](https://github.com/Technoetic/naver-blog-seo-geo/issues/new/choose)로 알려 주세요.

<a name="import"></a>

## 1. 폴더 가져오기

1. [naver-blog-skill.zip](https://github.com/Technoetic/naver-blog-seo-geo/releases/latest/download/naver-blog-skill.zip)을 내려받습니다.
2. 압축을 풉니다. Windows에서는 파일을 오른쪽 클릭해 **압축 풀기**를 누르고, Mac에서는 파일을 두 번 클릭합니다. Safari로 받아 이미 압축이 풀려 있으면 그대로 다음으로 넘어갑니다.
3. Aside 사이드바의 계정 메뉴에서 **설정**(Settings)을 열고 **기능 > 스킬**(Capabilities > Skills)로 갑니다. 사이드바가 보이지 않으면 <kbd>Ctrl</kbd>+<kbd>S</kbd>(Mac은 <kbd>Cmd</kbd>+<kbd>S</kbd>)를 누릅니다.
4. **가져오기**(Import)를 누르고, 압축을 푼 곳에서 `SKILL.md`가 들어 있는 `naver-blog` 폴더를 고릅니다. Windows에서는 `naver-blog-skill` 폴더 안에 `naver-blog` 폴더가 한 겹 더 있습니다.
5. 도구 막대의 **Ask Aside**를 누르거나 <kbd>Ctrl</kbd>+<kbd>E</kbd>(Mac은 <kbd>Cmd</kbd>+<kbd>E</kbd>)를 눌러 채팅창을 엽니다. `/naver-blog`를 입력하고 <kbd>Tab</kbd>을 누릅니다. 명령이 선택되면 설치가 끝난 것입니다.

<a name="paste"></a>

## 2. 내용 붙여 넣기

1. 1번 방법처럼 ZIP을 내려받아 압축을 풀고, `SKILL.md`를 메모장(Windows)이나 텍스트 편집기(Mac)로 엽니다.
2. Aside에서 **설정 > 기능 > 스킬**(Settings > Capabilities > Skills)을 엽니다. **가져오기**(Import) 옆의 **스킬 옵션 더보기**(More skill actions)를 누르고 **새 스킬 만들기**(Create new skill)를 고릅니다.
3. 아래 세 칸을 채웁니다. 접혀 있는 **활성화**(Activation)는 그대로 둡니다.
4. **만들기**(Create)를 누릅니다. 세 칸을 모두 채워야 누를 수 있습니다. 그런 다음 채팅창에서 `/naver-blog`를 입력하고 <kbd>Tab</kbd>을 누릅니다.

| 칸 | 붙여 넣을 내용 |
|---|---|
| 이름(Name) | `naver-blog` |
| 설명(Description) | 파일 위쪽 `description:` 뒤에 있는 큰따옴표 안의 문장 |
| 지침(Instructions) | 두 번째 `---` 줄 아래의 내용 전부 |

이 방법으로 넣은 스킬은 Aside가 파일을 새로 만듭니다. 설치 프로그램이 배포한 파일과 다르다고 알릴 수 있으니, 업데이트할 때도 새 내용을 다시 붙여 넣어 주세요.

<a name="installer"></a>

## 3. 설치 프로그램

Python 3.9 이상이 있는 Windows와 Mac에서 씁니다. 설치 프로그램 `install.py`는 `SKILL.md` 파일 하나를 Aside의 스킬 폴더에 넣습니다. 인터넷에는 접속하지 않고, 직접 고친 스킬은 덮어쓰지 않습니다.

1. [최신 릴리스](https://github.com/Technoetic/naver-blog-seo-geo/releases/latest)에서 이름이 `naver-blog-seo-geo-v`로 시작하는 ZIP을 내려받아 압축을 풉니다.
2. `install.py`가 보이는 폴더까지 들어갑니다. Windows에서는 폴더가 두 겹일 수 있습니다.
3. 그 폴더에서 명령 창을 엽니다. Windows에서는 파일 탐색기의 주소 칸에 `powershell`을 입력하고 <kbd>Enter</kbd>를 누릅니다. Mac에서는 터미널을 열어 `cd`와 한 칸 띄어쓰기를 입력하고, 폴더를 창으로 끌어다 놓은 뒤 <kbd>Enter</kbd>를 누릅니다.
4. 명령 두 줄을 차례로 실행합니다. 첫 줄은 설치하고, 둘째 줄은 아무것도 바꾸지 않고 확인만 합니다.

Windows

```powershell
py -3 install.py
py -3 install.py --check
```

Mac

```bash
python3 install.py
python3 install.py --check
```

Windows에서 `py`를 찾을 수 없다고 나오면 `python install.py`로 실행해 보세요. Mac에서 개발자 도구를 설치하라는 창이 뜨면 Python이 없는 것이니 창을 닫아 주세요. Python이 없어도 [1번 방법](#import)으로 설치할 수 있습니다.

### 계정이 여러 개일 때

설치 프로그램은 `u0, u1`처럼 있는 계정을 보여 주고 멈춥니다. 쓸 계정을 골라 명령 뒤에 붙여 주세요. 어느 쪽인지 모르겠으면 계정마다 한 번씩 설치해도 됩니다.

```powershell
py -3 install.py --account u0
py -3 install.py --account u0 --check
```

```bash
python3 install.py --account u0
python3 install.py --account u0 --check
```

제거하거나 복구할 때도 같은 계정을 붙입니다. Aside CLI를 따로 설치해 쓰신다면 `aside account status`로도 번호를 볼 수 있습니다.

### 제거하고 복구하기

Python이 없으면 Aside의 **설정 > 기능 > 스킬**(Settings > Capabilities > Skills)에서 `naver-blog` 옆의 옵션 단추를 누르고 **삭제**(Delete)를 고릅니다. 파일까지 지워지니 직접 고친 내용은 먼저 다른 곳에 옮겨 적어 두세요. 이 메뉴도 직접 눌러 보지는 못했습니다. 메뉴가 보이지 않으면 [업데이트하기](#update)에 적힌 스킬 폴더를 바탕 화면 같은 곳으로 옮기면 됩니다.

설치 프로그램으로는 아래 명령을 씁니다.

```powershell
py -3 install.py --uninstall
py -3 install.py --restore 012345abcdef
```

```bash
python3 install.py --uninstall
python3 install.py --restore 012345abcdef
```

`--uninstall`은 스킬을 지우지 않고 백업 폴더로 옮깁니다. 복구할 때는 `012345abcdef` 자리에 화면에 나온 **12자리 ID**를 적습니다. ID를 잊었다면 `skills` 폴더의 `.user.naver-blog-backups` 안에 있는 폴더의 이름을 보면 됩니다. Mac의 Finder는 점으로 시작하는 폴더를 숨기니 <kbd>Cmd</kbd>+<kbd>Shift</kbd>+<kbd>.</kbd>을 눌러 보이게 하세요.

- **이전 버전으로 돌아가려면** 먼저 `--uninstall`로 지금 버전을 제거하고, 업데이트할 때 나온 ID로 `--restore`를 실행합니다.
- 복구하면 백업이 제자리로 옮겨지므로 같은 ID를 다시 쓸 수 없습니다.
- 백업이 더 필요하지 않으면 내용을 확인하고 그 ID의 폴더만 지우면 됩니다.

### 설치하지 못했다고 나올 때

| 화면에 나온 말 | 이유 | 할 일 |
|---|---|---|
| 배포한 파일과 달라서 손대지 않았습니다 | 스킬을 직접 고쳤거나, 다른 곳에서 받은 스킬이거나, 가져오기로 넣을 때 파일의 모양이 바뀌었습니다. | 화면에 나온 폴더를 바탕 화면 같은 곳으로 옮기고 다시 실행합니다. 제거하려던 것이면 옮기는 것으로 끝입니다. 직접 쓴 내용은 옮긴 폴더에 남아 있습니다. |
| 다른 폴더로 이어지는 링크가 경로에 있어 | 사용자 폴더를 다른 드라이브로 연결해 두었습니다. | [1번 방법](#import)으로 설치합니다. |
| 권한이 없거나, 다른 프로그램이 파일을 쓰고 있습니다 | Aside가 스킬을 열어 두었거나 폴더에 쓸 수 없습니다. | Aside를 완전히 끄고 다시 실행합니다. |
| 설치할 스킬 파일을 찾지 못했습니다 | ZIP에서 `install.py`만 꺼냈습니다. | 압축을 모두 풀고, 풀린 폴더에서 실행합니다. |

도중에 문제가 생기면 옮기던 스킬을 제자리로 돌려놓습니다. 돌려놓지 못한 스킬이 있으면 그 위치를 화면에 알려 줍니다. FAT32나 exFAT로 쓰는 USB 메모리에는 설치할 수 없습니다.

<details>
<summary><strong>다른 프로그램에서 설치 프로그램을 부를 때</strong></summary>

`--account` 대신 `--skills-dir "폴더"`로 `skills/user` 폴더를 직접 지정할 수 있습니다. 끝날 때 돌려주는 값은 성공하면 0, 설치나 확인에 실패하면 1, 옵션이 잘못되면 2입니다.

</details>

<a name="update"></a>

## 업데이트하기

지금 쓰는 스킬을 직접 고친 적이 있다면 고친 내용을 먼저 다른 곳에 옮겨 적어 두세요.

### Python 없이

이전 스킬이 있는 상태에서 가져오기를 하면 새 버전으로 바뀌는지는 확인하지 못했습니다. 이전 스킬을 먼저 치우고 [폴더 가져오기](#import)를 해 주세요.

치울 때는 아래 폴더를 바탕 화면 같은 곳으로 옮깁니다. 제자리에서 이름만 바꾸면 이전 스킬이 목록에 남을 수 있습니다. v0.1.0을 쓰셨다면 옆에 있는 `naver-review`와 `naver-measure` 폴더도 함께 옮겨 주세요.

| 컴퓨터 | 이전 스킬의 위치 | 여는 방법 |
|---|---|---|
| Windows | `%USERPROFILE%\.aside\u\0\skills\user\naver-blog` | 파일 탐색기의 주소 칸에 `%USERPROFILE%\.aside\u`를 붙여 넣고 <kbd>Enter</kbd> |
| Mac | `~/.aside/u/0/skills/user/naver-blog` | Finder의 **이동 > 폴더로 이동**에 `~/.aside/u`를 입력 |

`u` 다음의 `0`은 계정 번호입니다. 계정이 여러 개면 `1`, `2` 폴더도 있습니다. Mac의 위치는 Aside 도움말에 나온 `~/.aside`를 따라 적었고, 실제 Mac에서 열어 보지는 못했습니다.

### 설치 프로그램으로

새 ZIP을 받아 압축을 풀고 [설치 명령](#installer)을 그대로 실행합니다. v0.1.0부터 v0.4.0까지의 스킬을 알아보고 새 버전으로 바꿉니다. v0.1.0에 따로 있던 `naver-review`와 `naver-measure`는 `naver-blog` 하나로 합칩니다. 이전 스킬은 지우지 않고 백업하며, 되돌릴 때 쓸 명령을 화면에 보여 줍니다.

<a name="sync"></a>

## 여러 컴퓨터에서 쓰기

**설정 > 기기 > 동기화**(Settings > Devices > Sync)에서 동기화를 켜면, 직접 넣은 스킬이 같은 계정으로 로그인한 다른 컴퓨터에도 나타납니다. **스킬 및 지침**(Skills and instructions)은 처음부터 선택돼 있습니다. 동기화는 컴퓨터마다 처음에는 꺼져 있고, 켜지 않았다면 컴퓨터마다 따로 설치해야 합니다.

> [!WARNING]
> 동기화를 켜면 스킬뿐 아니라 **북마크와 방문 기록, 로그인한 사이트의 쿠키, 메모리, AI 로그인 정보도 함께 선택돼 있습니다.** 스킬만 옮기려면 나머지 항목을 꺼 주세요. [Aside의 동기화 도움말](https://docs.aside.com/help/devices)

동기화를 쓴다면 한 대에서만 업데이트해 주세요. 두 대에서 따로 바꾸면 Aside가 두 파일을 모두 남기고 어느 쪽을 쓸지 고르게 합니다.

<a name="checksum"></a>

## 내려받은 파일 확인하기

꼭 해야 하는 일은 아닙니다. 파일이 깨지지 않고 받아졌는지 보고 싶을 때, 릴리스에 함께 올린 [SHA256SUMS.txt](https://github.com/Technoetic/naver-blog-seo-geo/releases/latest/download/SHA256SUMS.txt)를 엽니다. 파일을 받은 폴더에서 아래 명령을 실행해 나온 값이, `SHA256SUMS.txt`에서 같은 파일 이름 앞에 적힌 값과 같으면 됩니다. 대문자와 소문자는 달라도 괜찮습니다.

Windows

```powershell
Get-FileHash naver-blog-skill.zip -Algorithm SHA256
```

Mac

```bash
shasum -a 256 naver-blog-skill.zip
```

[GitHub CLI](https://cli.github.com)를 쓰신다면 이 저장소가 올린 그 파일이 맞는지도 확인할 수 있습니다. `v0.4.1` 자리에 받은 버전을 적습니다.

```sh
gh release verify-asset v0.4.1 naver-blog-skill.zip -R Technoetic/naver-blog-seo-geo
```

Safari가 압축을 저절로 풀었다면 확인할 ZIP이 없을 수 있습니다. 이때는 다른 브라우저로 다시 받아 주세요. GitHub가 릴리스마다 자동으로 붙이는 `Source code (zip)`과 `Source code (tar.gz)`의 값은 `SHA256SUMS.txt`에 없습니다. 값을 확인하려면 `naver-blog-skill.zip`이나 `naver-blog-seo-geo-v`로 시작하는 ZIP을 받아 주세요.
