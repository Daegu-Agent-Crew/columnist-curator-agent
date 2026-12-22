package com.daegu.curator

/** 화면에 그대로 보여도 되는 오류. 키·토큰·원격 응답 본문을 메시지에 넣지 않는다. */
open class UserFacingException(message: String) : RuntimeException(message)

/** 정책상 가져올 수 없는 주소(스킴·localhost·내부·사설 IP). 접근을 우회하지 않고 붙여넣기를 안내한다. */
class BlockedUrlException(message: String) : UserFacingException(message)
