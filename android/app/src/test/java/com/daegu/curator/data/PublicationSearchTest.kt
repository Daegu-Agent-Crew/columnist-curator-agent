package com.daegu.curator.data

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 원본 api_publications 의 `instr(lower(title || ' ' || summary), lower(?)) > 0` 와 같은 판정인지 본다. */
class PublicationSearchTest {
    private fun rec(title: String, summary: String? = null) =
        JSONObject().put("title", title).apply { if (summary != null) put("summary", summary) }

    @Test
    fun matchesTitleOrPublishedBodySummary() {
        assertTrue(PublicationSearch.matches(rec("물류 자동화", "야간 분류를 바꾼 현장"), "물류"))
        assertTrue(PublicationSearch.matches(rec("물류 자동화", "야간 분류를 바꾼 현장"), "야간 분류"))
        assertFalse(PublicationSearch.matches(rec("물류 자동화", "야간 분류를 바꾼 현장"), "커피"))
    }

    @Test
    fun foldsOnlyAsciiCaseLikeSqliteLower() {
        assertTrue(PublicationSearch.matches(rec("Night Shift", "METR study"), "night"))
        assertTrue(PublicationSearch.matches(rec("x", "METR study"), "metr STUDY"))
        // SQLite lower() 는 ASCII 만 바꾼다 — 원본도 É 와 é 를 다른 글자로 본다.
        assertFalse(PublicationSearch.matches(rec("ÉCOLE"), "école"))
    }

    @Test
    fun titleAndSummaryAreJoinedWithOneSpaceAsInTheOriginal() {
        assertTrue(PublicationSearch.matches(rec("끝말", "첫말"), "끝말 첫말"))
        assertFalse(PublicationSearch.matches(rec("끝말", "첫말"), "끝말첫말"))
    }

    @Test
    fun recordsWithoutSummaryAreSearchedByTitle() {
        assertTrue(PublicationSearch.matches(rec("예전 글"), "예전"))
        assertFalse(PublicationSearch.matches(rec("예전 글"), "본문"))
    }

    @Test
    fun queryIsTrimmedAndCappedAt200Characters() {
        assertEquals("물류", PublicationSearch.query("  물류 \n"))
        assertEquals(200, PublicationSearch.query("가".repeat(300)).length)
        assertTrue(PublicationSearch.matches(rec("t", "가".repeat(200)), "가".repeat(250)))
    }
}
