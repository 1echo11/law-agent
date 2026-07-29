import { prisma } from "../lib/prisma";

export async function listFavorites(userId: string) {
  return prisma.favoriteArticle.findMany({
    where: { userId },
    orderBy: { createdAt: "desc" },
  });
}

export async function addFavorite(
  userId: string,
  data: {
    lawName: string;
    articleNumber?: string;
    chapter?: string;
    snippet: string;
    sourceFileId?: string;
  },
) {
  return prisma.favoriteArticle.upsert({
    where: {
      userId_lawName_articleNumber: {
        userId,
        lawName: data.lawName,
        articleNumber: data.articleNumber ?? null,
      },
    },
    update: {},
    create: {
      userId,
      lawName: data.lawName,
      articleNumber: data.articleNumber ?? null,
      chapter: data.chapter ?? null,
      snippet: data.snippet,
      sourceFileId: data.sourceFileId ?? null,
    },
  });
}

export async function removeFavorite(
  userId: string,
  lawName: string,
  articleNumber: string | null,
) {
  try {
    await prisma.favoriteArticle.delete({
      where: {
        userId_lawName_articleNumber: {
          userId,
          lawName,
          articleNumber,
        },
      },
    });
    return true;
  } catch {
    return false;
  }
}
