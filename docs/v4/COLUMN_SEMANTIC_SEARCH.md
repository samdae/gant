# 컬럼인사이트 의미 검색

Windows의 `TradingAgents Column Semantic Search` 작업이 로그인 시 `pythonw.exe`로 로컬 검색 서비스를 실행한다. v4 서버는 검색어를 `http://127.0.0.1:18743/search`에 전달하고, 일치하는 공개 글 ID와 원문 버전을 대조해 결과에 사용한다. 의미 검색은 기존 수집기가 만든 공개 글 목록과 파일을 읽는다.

모델은 `intfloat/multilingual-e5-base`이며 리비전은 `835193815a3936a24a0ee7dc9e3d48c1fbb19c55`다. 검색어에는 E5의 `query: `, 자료에는 `passage: ` 접두사를 쓴다. 글마다 제목·요약 또는 미리보기 한 개를 색인하고, 보관한 본문은 제목을 붙인 겹치는 256토큰 구간으로 끝까지 색인한다. 본문이 없는 글은 보관된 자료 범위에서 검색된다. 구간 중 가장 가까운 점수를 글 점수로 사용하고 코퍼스 중앙값과 최고점에 따라 최소 유사도를 조정한다.

컬럼 관계 수집기는 같은 `/search`에 `before_post_id`와 `before_version`을 함께 전달한다. 이 요청은 해당 원문 버전의 색인이 준비돼야 성공한다. 발행 시각이 엄격히 앞선 글만 대상으로 최소 유사도와 순위를 계산하며, 동시 발행분도 제외한다. 응답의 `passage_index`와 `passage_count`는 긴 글에서 검증할 문단을 고르는 데 사용한다. 일반 보관함 검색은 전체 발행 기간을 대상으로 동작한다.

벡터 파일은 `TradingAgents-research-data\mer-blog\archive\semantic` 아래에 글 ID별로 저장한다. 모델 리비전, 분할 방식, 연산 방식에 맞는 캐시를 사용한다. 처음 실행할 때 최신 글부터 색인을 만들고, 서버를 다시 켜면 같은 버전의 완성 파일을 읽는다. 원문 색인이 교체되었는지 15초마다 확인하며 새 글·바뀐 글만 임베딩한다. 공개 목록에서 빠진 글은 검색 대상에서도 빠진다.

## Windows 복구

별도 환경은 `%LOCALAPPDATA%\TradingAgentsV4\column-semantic-python`이다. PyTorch 2.6과 Transformers 4.49를 사용하는 Python 3.12 환경, 모델 스냅샷은 사용자 Hugging Face 캐시에 둔다. GPU 런타임은 CUDA 12.4용이며 NVIDIA GPU에서 FP16으로 추론한다. GPU를 쓸 수 없으면 CPU에서 양자화한 선형층으로 추론한다.

```powershell
$venv = Join-Path $env:LOCALAPPDATA 'TradingAgentsV4\column-semantic-python'
uv venv --python 3.12 $venv
uv pip install --python "$venv\Scripts\python.exe" --index-url https://download.pytorch.org/whl/cu124 'torch==2.6.0+cu124'
uv pip install --python "$venv\Scripts\python.exe" 'transformers==4.49.0' 'numpy<3'
```

모델 캐시가 비어 있으면 등록 전에 고정 리비전의 파일을 준비한다. 아래는 v4 체크아웃의 PowerShell에서 실행한다.

```powershell
& "$venv\Scripts\python.exe" -c "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-base',revision='835193815a3936a24a0ee7dc9e3d48c1fbb19c55',allow_patterns=['*.json','model.safetensors','sentencepiece.bpe.model'])"
.\scripts\register-column-semantic-search.ps1 -StartNow
Invoke-RestMethod http://127.0.0.1:18743/ready
$body = [Text.Encoding]::UTF8.GetBytes((@{query='통화정책과 엔화';limit=8} | ConvertTo-Json -Compress))
Invoke-RestMethod http://127.0.0.1:18743/search -Method Post -ContentType 'application/json' -Body $body
```

`/ready`의 `indexed`는 검색에 실제 반영된 글 수다. `phase=ready`, `remaining=0`이면 전체 공개 글 색인이 준비된 것이다. 첫 색인 중에도 사용 가능한 글은 조회할 수 있다. 캐시 재생성이나 모델 교체 중에는 동일 작업을 중복 기동하지 않는다.
