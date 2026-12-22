package com.daegu.curator

/** 화면에 그대로 보여도 되는 오류. 키·토큰·원격 응답 본문을 메시지에 넣지 않는다. */
class UserFacingException(message: String) : RuntimeException(message)
