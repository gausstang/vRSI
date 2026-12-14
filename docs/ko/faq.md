# 자주 묻는 질문

[English](../faq.md) · [简体中文](../zh-CN/faq.md) · [日本語](../ja/faq.md) · **한국어** · [Español](../es/faq.md) · [Deutsch](../de/faq.md) · [Français](../fr/faq.md)

## 프로그램이 여러 프로세스를 실행합니다. 어느 프로세스에 vRSI를 넣고, 충돌은 어떻게 피하나요?

기록하는 것은 결정하는 프로세스뿐입니다. 즉 후보를 만들고, 결과를 모으고, 채택하거나 기각하는 제어 루프입니다.
워커, 평가용 하위 프로세스, 모델 서버는 스토어를 열지 않고 결과를 제어 프로세스에 돌려주며, 제어 프로세스가
`rec.eval(...)`과 `rec.model_call(...)`로 기록합니다. 제어 프로세스 안의 스레드는 그 하나의 `Recorder`를 함께 써도
됩니다. `Recorder`는 자신을 연 프로세스에서만 씁니다. `fork`로 시작한 자식은 이를 물려받지만, 그 복사본을 통한
쓰기는 `StoreLocked`로 거부됩니다(`rec.errors`에 세어지고 로그에 남거나, `strict=True`이면 발생). 그래서 해시 체인은
온전히 유지됩니다.

서로 독립된 루프(두 실험, GPU별 루프)는 각자 자기 스토어 디렉터리를 씁니다. 여러 스토어를 한 페이지에서 보려면
각각을 [중앙 노드](center.md)로 보내세요. 이 버전은 여러 프로세스가 한 스토어에 쓰는 것을 지원하지 않습니다.

예와 자세한 내용: [빠른 시작 7절](quickstart.md#7-프로그램이-여러-프로세스를-실행하는-경우).

## 두 번째 프로세스가 같은 스토어를 열면 어떻게 되나요?

곧바로 거부됩니다. 아무것도 기록되지 않고 아무것도 합쳐지지 않습니다.

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked`는 `vrsi.StoreError`의 하위 클래스입니다. 같은 프로세스의 두 번째 `Recorder`도 마찬가지입니다. 잠금은
첫 번째 `Recorder`를 닫거나 그 프로세스가 끝날 때(충돌 후 포함) 풀립니다. 읽기만 하는 명령(`vrsi serve`, `verify`,
`report`, `items`, `metrics`, `vrsi-center uplink`)은 루프가 쓰는 동안에도 동작합니다.
