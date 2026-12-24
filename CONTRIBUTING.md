# 의견 보내기와 고치기

## 써 보셨다면

**블로그를 하는 분의 경험이 가장 필요합니다.** 지금까지의 [비교 시험](docs/trial-v0.4.0.md)은 답을 AI가 골랐습니다. 사람이 써 보고 어땠는지는 아직 모릅니다.

- [써 본 이야기](https://github.com/Technoetic/naver-blog-seo-geo/issues/new?template=tried.yml): 무엇을 부탁했고, 받은 글을 얼마나 고쳐서 올렸는지 알려 주세요. 좋았던 점보다 고친 점이 더 도움이 됩니다.
- [안 되는 것](https://github.com/Technoetic/naver-blog-seo-geo/issues/new?template=problem.yml): 설치가 안 되거나 도구가 멈추면 어디까지 되었는지 적어 주세요.
- 보안 문제는 이슈 대신 [비공개 신고](https://github.com/Technoetic/naver-blog-seo-geo/security/advisories/new)로 보내 주세요.

이슈는 누구나 볼 수 있습니다. 이름, 전화번호, 가게 매출처럼 알리고 싶지 않은 내용은 지우고 적어 주세요.

## 스킬 문장을 고칠 때

스킬의 본문은 [SKILL.md](skills/naver-blog/SKILL.md) 하나입니다. **좋아 보이는 문장도 답을 나쁘게 만들 수 있습니다.** v0.4.1에서는 ‘직접 해 본 이야기를 한두 개 넣어 고쳐 주세요’라는 한 줄을 글감만 받고 쓴 글에 붙이게 했다가, 그런 부탁 62건에서 잰 점수가 5점 만점에서 0.31점이 떨어져 뺐습니다. 그래서 아래 순서로 확인합니다.

1. **까닭을 적습니다.** 네이버 안내의 주소나, 스킬이 틀리게 답한 부탁과 답이면 됩니다.
2. **합격선을 먼저 정합니다.** 답을 받은 뒤에 정하면 결과에 맞추게 됩니다. v0.4.1에서는 ‘종합 점수와 사실 점수의 95% 구간이 통째로 0 아래면 쓰지 않는다’로 정했습니다.
3. **정해 둔 요청 60건을 돌립니다.** [run_trial.py](scripts/run_trial.py)를 `--requests evals/cases.jsonl`로 실행하고 `--judge`를 두 번 적습니다. AI를 부르는 명령의 예는 [시험 기록](docs/trial-v0.4.0.md#run-again)에 있습니다. 심사 AI 하나가 답마다 두 번 판정하므로, 둘이면 네 번입니다. 네 번 모두 맞다고 한 답이 51건 이상이고, 네 번 모두 틀렸다고 한 답이 없어야 합니다. 같은 답을 다시 채점해도 한두 건은 달라집니다. 지금까지의 기록은 Claude Opus 5.6과 Claude Sonnet 5.6으로 판정했습니다.
4. **이전 본문과 견줍니다.** 고친 곳이 걸릴 만한 부탁을 새로 지어 `--requests`에, 이전 본문을 `--against`에 적습니다. 문안을 고치면서 답을 읽어 본 부탁은 여기에 쓰지 않습니다. 이전 본문은 고치기 전에 저장소 밖에 복사해 둡니다. 새 부탁은 한 번 보면 다시 쓰기 어려우니 60건을 통과한 다음에 씁니다. 두 본문의 답은 모두 새로 받습니다.
5. **기록을 고칩니다.** [시험 기록](docs/trial-v0.4.0.md#published-text)에 고친 곳을 적습니다. 지문의 표에서는 ‘배포한 본문’을 새 지문으로 바꾸고, 직전 버전의 본문을 한 줄로 남깁니다. 빠뜨리면 `tests/test_trial.py`가 실패합니다. 네이버 안내를 새로 근거로 삼았다면 [공식 안내 변경 확인](docs/guide-checks.md)도 함께 고칩니다.

AI를 부를 수 없다면 1번만 적어 이슈로 보내 주셔도 됩니다.

## 도구를 고칠 때

Python 3.9 이상의 표준 라이브러리만 씁니다. 도구는 인터넷에 접속하지 않습니다(Aside로 안내를 여는 `check_guides.py`와, 적어 준 명령으로 AI를 부르는 `run_trial.py`는 빼고). 고친 동작에는 시험을 붙이고 모두 돌려 봅니다.

```sh
python -m unittest discover -s tests -v
```

PR을 올리면 GitHub Actions가 Windows, Mac, Linux에서 같은 시험을 돌립니다. `all-passed`가 통과해야 `main`에 합칠 수 있습니다.

## 새 버전을 내보낼 때

1. **직전 버전의 본문을 [install.py](install.py)가 알아보게 합니다.** `RELEASED`에 지문을 넣고, `tests/fixtures/install/` 아래에 그 본문을 둡니다. [설치 안내](docs/installation.md#update)의 ‘v0.1.0부터 …까지’도 직전 버전으로 고칩니다. 빠뜨리면 그 버전을 쓰던 사람이 업데이트하지 못하고, 시험이 실패합니다.
2. **버전을 세 곳에 적습니다.** [배지 그림](docs/art/badge-release.svg), README의 배지 설명, [CHANGELOG.md](CHANGELOG.md)의 맨 위입니다. 셋이 다르면 시험이 실패합니다.
3. **PR을 `main`에 합치고, 합친 커밋에 태그를 답니다.** 태그는 `v0.4.1` 모양입니다. 태그에서도 시험이 모두 통과하는지 봅니다.
4. **배포 파일 세 개를 만듭니다.** 같은 커밋에서는 어느 컴퓨터에서나 똑같은 파일이 나옵니다.

   ```sh
   python scripts/build_release.py ../release
   ```

5. **릴리스를 초안으로 만들어 세 파일을 모두 올린 다음 공개합니다.** v0.4.0부터는 공개한 릴리스의 파일과 태그를 바꿀 수 없게 해 두었습니다. 잘못 올렸다면 새 버전을 냅니다.
6. **올린 파일을 확인합니다.** 공개하면 [Release files](https://github.com/Technoetic/naver-blog-seo-geo/actions/workflows/release-check.yml)가 태그에서 파일을 다시 만들어 올린 파일과 한 바이트씩 견줍니다. 실패하면 배포 파일이 태그의 내용과 다른 것이니 새 버전을 냅니다.
