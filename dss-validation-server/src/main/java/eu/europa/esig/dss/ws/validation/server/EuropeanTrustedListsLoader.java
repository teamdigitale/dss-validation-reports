/**
 * DSS - Digital Signature Services
 * Copyright (C) 2015 European Commission, provided under the CEF programme
 * <p>
 * This file is part of the "DSS - Digital Signature Services" project.
 * <p>
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 * <p>
 * This library is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Lesser General Public License for more details.
 * <p>
 * You should have received a copy of the GNU Lesser General Public
 * License along with this library; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA
 */
package eu.europa.esig.dss.ws.validation.server;

import eu.europa.esig.dss.service.http.commons.CommonsDataLoader;
import eu.europa.esig.dss.service.http.commons.FileCacheDataLoader;
import eu.europa.esig.dss.spi.tsl.TrustedListsCertificateSource;
import eu.europa.esig.dss.spi.x509.CertificateSource;
import eu.europa.esig.dss.spi.x509.CommonCertificateSource;
import eu.europa.esig.dss.tsl.function.GrantedTrustService;
import eu.europa.esig.dss.tsl.function.OfficialJournalSchemeInformationURI;
import eu.europa.esig.dss.tsl.function.TLPredicateFactory;
import eu.europa.esig.dss.tsl.job.TLValidationJob;
import eu.europa.esig.dss.tsl.source.LOTLSource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;
import java.io.File;
import java.security.KeyStore;
import java.security.cert.X509Certificate;
import java.util.Arrays;

/**
 * Loader for European Trusted Lists (eIDAS).
 * Based on the PycharmProjects/dss EuropeanTrustedListsLoader.
 */
public class EuropeanTrustedListsLoader {

	private static final Logger LOG = LoggerFactory.getLogger(EuropeanTrustedListsLoader.class);

	private static final String EU_LOTL_URL = "https://ec.europa.eu/tools/lotl/eu-lotl.xml";
	private static final String EU_OJ_URL = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=uriserv:OJ.C_.2019.276.01.0001.01.ENG";

	private TrustedListsCertificateSource trustedListsCertificateSource;
	private TLValidationJob tlValidationJob;
	private boolean initialized = false;

	/**
	 * Initialize the European Trusted Lists loader.
	 */
	public void initialize() {
		if (initialized) {
			LOG.info("Trusted Lists already initialized");
			return;
		}

		try {
			LOG.info("=== EUROPEAN TRUSTED LISTS INITIALIZATION ===");

			tlValidationJob = new TLValidationJob();

			LOTLSource europeanLOTL = new LOTLSource();
			europeanLOTL.setUrl(EU_LOTL_URL);
			europeanLOTL.setPivotSupport(true);
			europeanLOTL.setTLVersions(Arrays.asList(5, 6));
			europeanLOTL.setLotlPredicate(TLPredicateFactory.createEULOTLPredicate());
			europeanLOTL.setTlPredicate(TLPredicateFactory.createEUTLPredicate());
			europeanLOTL.setTrustServicePredicate(new GrantedTrustService());

			CommonCertificateSource initialCertificateSource = loadTrustedCertificatesFromJavaKeystore();
			europeanLOTL.setCertificateSource(initialCertificateSource);
			LOG.info("LOTL config: pivotSupport={}, EU predicates enabled, trusted certs from Java keystore: {}",
					europeanLOTL.isPivotSupport(), initialCertificateSource.getNumberOfCertificates());

			europeanLOTL.setSigningCertificatesAnnouncementPredicate(
					new OfficialJournalSchemeInformationURI(EU_OJ_URL));

			CommonsDataLoader dataLoader = new CommonsDataLoader();

			try {
				org.apache.hc.core5.ssl.TrustStrategy trustAllStrategy = (chain, authType) -> true;
				dataLoader.setTrustStrategy(trustAllStrategy);
				LOG.info("TrustStrategy set to accept all SSL certs (for TL download)");
			} catch (Exception e) {
				LOG.warn("Could not set TrustStrategy: {}. Using default.", e.getMessage());
			}

			FileCacheDataLoader onlineLoader = new FileCacheDataLoader();
			onlineLoader.setDataLoader(dataLoader);
			onlineLoader.setCacheExpirationTime(0);
			File cacheDir = new File(System.getProperty("user.dir"), "tl-cache");
			onlineLoader.setFileCacheDirectory(cacheDir);
			LOG.info("TL cache directory: {} (online refresh, cache expiration disabled)", cacheDir.getAbsolutePath());

			tlValidationJob.setOnlineDataLoader(onlineLoader);
			tlValidationJob.setListOfTrustedListSources(europeanLOTL);

			trustedListsCertificateSource = new TrustedListsCertificateSource();
			tlValidationJob.setTrustedListCertificateSource(trustedListsCertificateSource);

			LOG.info("Loading European Trusted Lists...");
			try {
				tlValidationJob.onlineRefresh();
			} catch (Exception e) {
				LOG.error("Error during Trusted Lists refresh: {}", e.getMessage(), e);
			}

			int certificateCount = trustedListsCertificateSource.getNumberOfCertificates();
			LOG.info("Certificates loaded from Trusted Lists: {}", certificateCount);

			if (certificateCount > 0) {
				initialized = true;
				LOG.info("European Trusted Lists loaded successfully");
			} else {
				LOG.warn("No certificates loaded from Trusted Lists");
			}

		} catch (Exception e) {
			LOG.error("Error loading Trusted Lists: {}", e.getMessage(), e);
			throw new RuntimeException("Cannot load European Trusted Lists", e);
		}
	}

	public boolean isInitialized() {
		return initialized;
	}

	public CertificateSource getTrustedListsCertificateSource() {
		if (!initialized) {
			throw new IllegalStateException("Trusted Lists not initialized. Call initialize() first.");
		}
		return trustedListsCertificateSource;
	}

	public int getCertificateCount() {
		if (!initialized) {
			return 0;
		}
		return trustedListsCertificateSource.getNumberOfCertificates();
	}

	private CommonCertificateSource loadTrustedCertificatesFromJavaKeystore() {
		CommonCertificateSource certificateSource = new CommonCertificateSource();

		try {
			TrustManagerFactory trustManagerFactory = TrustManagerFactory.getInstance(
					TrustManagerFactory.getDefaultAlgorithm());
			trustManagerFactory.init((KeyStore) null);

			int totalAdded = 0;
			for (TrustManager trustManager : trustManagerFactory.getTrustManagers()) {
				if (trustManager instanceof X509TrustManager) {
					X509Certificate[] certificates = ((X509TrustManager) trustManager).getAcceptedIssuers();
					if (certificates != null && certificates.length > 0) {
						for (X509Certificate cert : certificates) {
							try {
								certificateSource.addCertificate(
										eu.europa.esig.dss.spi.DSSUtils.loadCertificate(cert.getEncoded()));
								totalAdded++;
							} catch (Exception e) {
								LOG.debug("Could not add cert to trust store: {}", e.getMessage());
							}
						}
					}
				}
			}
			LOG.info("Added {} trusted certs from Java keystore", totalAdded);
		} catch (Exception e) {
			LOG.warn("Could not load certs from Java keystore: {}", e.getMessage());
		}

		return certificateSource;
	}
}
