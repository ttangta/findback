<template>
  <section class="panel empty-state">
    <h1>접근 권한이 없습니다</h1>
    <p>현재 계정으로는 이 기능을 사용할 수 없습니다.</p>
    <RouterLink class="button button-primary" :to="{ name: 'items' }">습득물 찾기</RouterLink>
  </section>
</template>
