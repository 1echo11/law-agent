import * as favoriteRepository from "../repositories/favorite.repository";

export async function getFavorites(userId: string) {
  return favoriteRepository.listFavorites(userId);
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
  return favoriteRepository.addFavorite(userId, data);
}

export async function removeFavorite(
  userId: string,
  lawName: string,
  articleNumber?: string,
) {
  return favoriteRepository.removeFavorite(userId, lawName, articleNumber ?? null);
}
